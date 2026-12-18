"""Custom user model and the student profile that stores enrollment data."""

import uuid
from pathlib import Path

from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator
from django.db import models, transaction
from django.urls import reverse
from django.utils import timezone

DEPARTMENT_CHOICES = [
    ("Computer Engineering", "Computer Engineering"),
    ("Information Technology", "Information Technology"),
    ("Artificial Intelligence & Data Science (AI & DS)", "Artificial Intelligence & Data Science (AI & DS)"),
    ("Computer Engineering — Software Engineering", "Computer Engineering — Software Engineering"),
    ("Computer Science & Engineering — IoT & Cybersecurity (including Blockchain)", "Computer Science & Engineering — IoT & Cybersecurity (including Blockchain)"),
    ("Computer Science & Engineering — Data Science", "Computer Science & Engineering — Data Science"),
    ("Computer Science & Engineering — AI & Machine Learning (CSE - AI & ML)", "Computer Science & Engineering — AI & Machine Learning (CSE - AI & ML)"),
    ("Computer Science & Engineering — Artificial Intelligence (CSE - AI)", "Computer Science & Engineering — Artificial Intelligence (CSE - AI)"),
    ("Electronics & Telecommunication Engineering (E&TC)", "Electronics & Telecommunication Engineering (E&TC)"),
    ("Mechanical Engineering", "Mechanical Engineering"),
    ("Civil Engineering", "Civil Engineering"),
    ("Instrumentation & Control Engineering", "Instrumentation & Control Engineering"),
    ("Chemical Engineering", "Chemical Engineering"),
]

YEAR_CHOICES = [
    (1, "First Year"),
    (2, "Second Year"),
    (3, "Third Year"),
    (4, "Fourth Year"),
    (5, "Post Graduate"),
]

ALLOWED_PROFILE_PICTURE_EXTENSIONS = ["jpg", "jpeg", "png", "webp"]
MAX_PROFILE_PICTURE_SIZE = 4 * 1024 * 1024  # 4 MB


def validate_profile_picture_size(image):
    if image.size > MAX_PROFILE_PICTURE_SIZE:
        raise ValidationError("Profile pictures must be smaller than 4 MB.")


def profile_picture_path(instance, filename):
    extension = Path(filename).suffix.lower() or ".jpg"
    owner = instance.student_id or instance.user_id
    return f"profile_pictures/{owner}/{uuid.uuid4().hex}{extension}"

class User(AbstractUser):
    """Application user with an explicit role.

    Administrators are staff accounts created with ``createsuperuser`` (or by
    another administrator); the role is never taken from a public form.
    """

    class Roles(models.TextChoices):
        ADMIN = "admin", "Administrator"
        STUDENT = "student", "Student"

    role = models.CharField(
        max_length=10, choices=Roles.choices, default=Roles.STUDENT, db_index=True
    )
    phone = models.CharField(max_length=20, blank=True)
    address = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta(AbstractUser.Meta):
        verbose_name = "User"
        verbose_name_plural = "Users"

    def __str__(self):
        return self.full_name

    def save(self, *args, **kwargs):
        # Staff accounts are administrators, whether created with
        # createsuperuser or promoted by an existing administrator.
        if self.is_staff or self.is_superuser:
            self.role = self.Roles.ADMIN
        super().save(*args, **kwargs)

    @property
    def full_name(self):
        name = self.get_full_name().strip()
        return name or self.username

    @property
    def initials(self):
        parts = [part for part in (self.first_name, self.last_name) if part.strip()]
        if not parts:
            return self.username[:2].upper()
        return "".join(part[0] for part in parts[:2]).upper()

    @property
    def avatar_picture(self):
        try:
            picture = self.student_profile.profile_picture
        except StudentProfile.DoesNotExist:
            return ""
        return picture.url if picture else ""

    @property
    def is_admin_user(self):
        """True only for active staff / administrator accounts."""
        return self.is_active and (self.is_staff or self.role == self.Roles.ADMIN)

    @property
    def is_student_user(self):
        return self.is_active and not self.is_staff and self.role == self.Roles.STUDENT

    def get_absolute_url(self):
        return reverse("admin_student_detail", kwargs={"pk": self.pk})


def _next_student_id():
    """Generate a readable, sequential student identifier."""
    year = timezone.now().year
    prefix = f"LIB-{year}-"
    last = (
        StudentProfile.objects.filter(student_id__startswith=prefix)
        .order_by("-student_id")
        .values_list("student_id", flat=True)
        .first()
    )
    sequence = 1
    if last:
        try:
            sequence = int(last.rsplit("-", 1)[1]) + 1
        except (IndexError, ValueError):
            sequence = StudentProfile.objects.filter(
                student_id__startswith=prefix
            ).count() + 1
    return f"{prefix}{sequence:04d}"


def _next_enrollment_number():
    """Generate the enrollment number a new student account is assigned."""
    year = timezone.now().year
    prefix = f"VITP-{year}-"
    highest = 0
    for code in StudentProfile.objects.filter(
        enrollment_number__startswith=prefix
    ).values_list("enrollment_number", flat=True):
        try:
            highest = max(highest, int(code.rsplit("-", 1)[1]))
        except (IndexError, ValueError):
            continue
    return f"{prefix}{highest + 1:04d}"


class StudentProfile(models.Model):
    """Enrollment details for one student account."""

    user = models.OneToOneField(
        User, on_delete=models.CASCADE, related_name="student_profile"
    )
    student_id = models.CharField(max_length=24, unique=True, editable=False)
    enrollment_number = models.CharField(max_length=30, unique=True, db_index=True)
    department = models.CharField(
        max_length=120, choices=DEPARTMENT_CHOICES, db_index=True
    )
    roll_number = models.CharField(max_length=40, blank=True, default="")
    prn = models.CharField(max_length=40, blank=True, default="")
    profile_picture = models.ImageField(
        upload_to=profile_picture_path,
        blank=True,
        default="",
        validators=[
            FileExtensionValidator(ALLOWED_PROFILE_PICTURE_EXTENSIONS),
            validate_profile_picture_size,
        ],
        help_text="JPG, PNG or WEBP up to 4 MB.",
    )
    year_of_study = models.PositiveSmallIntegerField(
        choices=YEAR_CHOICES, default=1, db_index=True
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Student profile"
        verbose_name_plural = "Student profiles"

    def __str__(self):
        return f"{self.user.full_name} ({self.student_id})"

    def save(self, *args, **kwargs):
        if not self.student_id:
            self.student_id = _next_student_id()
        if self.enrollment_number:
            self.enrollment_number = self.enrollment_number.strip().upper()
        else:
            # Enrollment numbers are assigned by the library, never typed by
            # the student: generate one the first time the profile is saved.
            self.enrollment_number = _next_enrollment_number()
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("admin_student_detail", kwargs={"pk": self.user_id})

    @property
    def year_label(self):
        return self.get_year_of_study_display()

    @property
    def account_status(self):
        return "Active" if self.user.is_active else "Deactivated"

    @property
    def account_status_tone(self):
        return "success" if self.user.is_active else "danger"

    @property
    def active_loans(self):
        return self.user.issues.filter(status="issued").count()

    @property
    def outstanding_fines(self):
        return self.user.fines.filter(is_paid=False).aggregate(
            total=models.Sum("amount")
        )["total"] or 0


def create_student(*, username, email, password, full_name,
                   department, year_of_study, enrollment_number=None,
                   roll_number="", prn="", phone="", address=""):
    """Create a student account and its profile atomically.

    Role and account status are set here, never from request data.
    """
    first_name, _, last_name = full_name.strip().partition(" ")
    with transaction.atomic():
        user = User.objects.create_user(
            username=username,
            email=email,
            password=password,
            first_name=first_name[:150],
            last_name=last_name[:150],
            role=User.Roles.STUDENT,
            phone=phone,
            address=address,
            is_staff=False,
            is_superuser=False,
            is_active=True,
        )
        profile = StudentProfile.objects.create(
            user=user,
            enrollment_number=enrollment_number,
            department=department,
            roll_number=roll_number,
            prn=prn,
            year_of_study=year_of_study,
        )
    return user, profile
