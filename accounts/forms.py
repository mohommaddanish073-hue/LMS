"""Authentication and profile forms.

All validation happens on the server. Roles are never read from submitted data.
"""

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import (
    AuthenticationForm,
    PasswordChangeForm,
    PasswordResetForm,
    SetPasswordForm,
    UserCreationForm,
)
from django.core.exceptions import ValidationError
from django.db import transaction

from .models import (
    DEPARTMENT_CHOICES,
    YEAR_CHOICES,
    StudentProfile,
    User,
    create_student,
)


class StyledFormMixin:
    """Adds consistent CSS classes to every widget in the form."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            existing = widget.attrs.get("class", "")
            if isinstance(widget, forms.CheckboxInput):
                css = "checkbox-input"
            elif isinstance(widget, (forms.Select, forms.SelectMultiple)):
                css = "select-input"
            elif isinstance(widget, forms.Textarea):
                css = "textarea-input"
            elif isinstance(widget, forms.FileInput):
                css = "file-input"
            else:
                css = "text-input"
            widget.attrs["class"] = f"{existing} {css}".strip()
            if isinstance(widget, (forms.TextInput, forms.EmailInput, forms.PasswordInput)):
                widget.attrs.setdefault("autocomplete", "off")


class StudentRegistrationForm(StyledFormMixin, UserCreationForm):
    full_name = forms.CharField(
        max_length=150,
        label="Full name",
        widget=forms.TextInput(attrs={"placeholder": "e.g. Ananya Sharma"}),
    )
    email = forms.EmailField(
        label="Email address",
        help_text="Use your VIT email address ending with @vit.edu.",
    )
    department = forms.ChoiceField(choices=DEPARTMENT_CHOICES, label="Department")
    roll_number = forms.CharField(
        max_length=40, label="Roll number",
        widget=forms.TextInput(attrs={"placeholder": "e.g. 21"}),
    )
    prn = forms.CharField(
        max_length=40, label="PRN",
        widget=forms.TextInput(attrs={"placeholder": "e.g. 123456789012"}),
    )
    year_of_study = forms.TypedChoiceField(
        choices=YEAR_CHOICES, coerce=int, label="Year of study", initial=1
    )

    class Meta:
        model = User
        fields = ("username", "email")
        labels = {"username": "Username"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].widget.attrs.update(
            {"autocomplete": "username", "placeholder": "e.g. ananya.sharma"}
        )
        self.fields["password1"].label = "Password"
        self.fields["password1"].help_text = "At least 8 characters. Avoid common words."
        self.fields["password2"].label = "Confirm password"

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        if User.objects.filter(username__iexact=username).exists():
            raise ValidationError("This username is already taken.")
        return username

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if not email.endswith("@vit.edu"):
            raise ValidationError(
                "Use your VIT email address ending with @vit.edu."
            )
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError("An account with this email already exists.")
        return email

    def clean_full_name(self):
        name = " ".join(self.cleaned_data["full_name"].split())
        if len(name) < 3:
            raise ValidationError("Enter the student's full name.")
        return name

    def save(self, commit=True):
        data = self.cleaned_data
        user, profile = create_student(
            username=data["username"],
            email=data["email"],
            password=data["password1"],
            full_name=data["full_name"],
            department=data["department"],
            roll_number=data["roll_number"],
            prn=data["prn"],
            year_of_study=data["year_of_study"],
        )
        self.instance = user
        self.profile = profile
        return user


class StudentLoginForm(StyledFormMixin, AuthenticationForm):
    error_messages = {
        "invalid_login": "Incorrect username or password. Please try again.",
        "inactive": "This account has been deactivated. Contact the library desk.",
    }
    username = forms.CharField(
        label="Username",
        widget=forms.TextInput(attrs={"autofocus": True, "placeholder": "Your username"}),
    )
    password = forms.CharField(
        label="Password",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )

    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if user.is_staff or user.role == User.Roles.ADMIN:
            raise ValidationError(
                "This is the student sign-in page. Staff members should use the "
                "administrator sign-in page.",
                code="staff_account",
            )


class AdminLoginForm(StyledFormMixin, AuthenticationForm):
    error_messages = {
        "invalid_login": "Incorrect administrator credentials.",
        "inactive": "This administrator account has been deactivated.",
    }
    username = forms.CharField(
        label="Administrator username",
        widget=forms.TextInput(attrs={"autofocus": True, "placeholder": "Staff username"}),
    )
    password = forms.CharField(
        label="Password",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )

    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if not (user.is_staff or user.role == User.Roles.ADMIN):
            raise ValidationError(
                "These credentials do not have administrator access. Students must use "
                "the student sign-in page.",
                code="not_admin",
            )


class ProfileForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = User
        fields = ["first_name", "last_name", "email", "phone", "address"]
        widgets = {"address": forms.Textarea(attrs={"rows": 3})}

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if (
            User.objects.filter(email__iexact=email)
            .exclude(pk=self.instance.pk)
            .exists()
        ):
            raise ValidationError("Another account already uses this email address.")
        return email


class ProfilePictureForm(StyledFormMixin, forms.ModelForm):
    profile_picture = forms.ImageField(
        label="Choose a profile picture",
        required=True,
        widget=forms.FileInput(attrs={"accept": "image/*"}),
        help_text="Choose a photo from your gallery. JPG, PNG or WEBP, up to 4 MB.",
    )

    class Meta:
        model = StudentProfile
        fields = ["profile_picture"]


class AdminStudentEditForm(StyledFormMixin, forms.Form):
    """Editable student details for administrators (never passwords or roles)."""

    first_name = forms.CharField(max_length=150, label="First name")
    last_name = forms.CharField(max_length=150, label="Last name", required=False)
    email = forms.EmailField(label="Email address")
    phone = forms.CharField(max_length=20, label="Phone", required=False)
    address = forms.CharField(
        label="Address", required=False, widget=forms.Textarea(attrs={"rows": 2})
    )
    enrollment_number = forms.CharField(max_length=30, label="Enrollment number")
    roll_number = forms.CharField(max_length=40, label="Roll number", required=False)
    prn = forms.CharField(max_length=40, label="PRN", required=False)
    department = forms.ChoiceField(choices=DEPARTMENT_CHOICES)
    year_of_study = forms.TypedChoiceField(
        choices=YEAR_CHOICES, coerce=int, label="Year of study"
    )

    def __init__(self, *args, student=None, **kwargs):
        self.student = student
        super().__init__(*args, **kwargs)
        if student is not None and not self.is_bound:
            profile = student.student_profile
            self.initial.update(
                {
                    "first_name": student.first_name,
                    "last_name": student.last_name,
                    "email": student.email,
                    "phone": student.phone,
                    "address": student.address,
                    "enrollment_number": profile.enrollment_number,
                    "roll_number": profile.roll_number,
                    "prn": profile.prn,
                    "department": profile.department,
                    "year_of_study": profile.year_of_study,
                }
            )

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        qs = User.objects.filter(email__iexact=email)
        if self.student:
            qs = qs.exclude(pk=self.student.pk)
        if qs.exists():
            raise ValidationError("Another account already uses this email address.")
        return email

    def clean_enrollment_number(self):
        number = self.cleaned_data["enrollment_number"].strip().upper()
        qs = StudentProfile.objects.filter(enrollment_number__iexact=number)
        if self.student:
            qs = qs.exclude(user=self.student)
        if qs.exists():
            raise ValidationError("This enrollment number belongs to another student.")
        return number

    @transaction.atomic
    def save(self):
        student = self.student
        data = self.cleaned_data
        student.first_name = data["first_name"]
        student.last_name = data["last_name"]
        student.email = data["email"]
        student.phone = data["phone"]
        student.address = data["address"]
        student.save()
        profile = student.student_profile
        profile.enrollment_number = data["enrollment_number"]
        profile.roll_number = data["roll_number"]
        profile.prn = data["prn"]
        profile.department = data["department"]
        profile.year_of_study = data["year_of_study"]
        profile.save()
        return student


class StyledPasswordChangeForm(StyledFormMixin, PasswordChangeForm):
    pass


class StyledSetPasswordForm(StyledFormMixin, SetPasswordForm):
    pass


class StyledPasswordResetForm(StyledFormMixin, PasswordResetForm):
    pass
