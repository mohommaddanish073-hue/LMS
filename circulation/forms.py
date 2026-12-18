"""Forms used by the circulation desk and by students."""

from datetime import timedelta
from decimal import Decimal

from django import forms
from django.utils import timezone

from accounts.forms import StyledFormMixin
from accounts.models import User
from books.models import Book

from .models import BookRequest


class IssueBookForm(StyledFormMixin, forms.Form):
    student = forms.ModelChoiceField(
        queryset=User.objects.none(),
        label="Student",
        empty_label="Select a student",
    )
    book = forms.ModelChoiceField(
        queryset=Book.objects.none(),
        label="Book",
        empty_label="Select a book",
    )
    due_date = forms.DateField(
        required=False,
        label="Due date",
        widget=forms.DateInput(attrs={"type": "date"}),
        help_text="Leave blank to apply the configured borrowing period.",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["student"].queryset = (
            User.objects.filter(
                role=User.Roles.STUDENT, is_staff=False, is_active=True
            )
            .select_related("student_profile")
            .order_by("first_name", "last_name")
        )
        self.fields["book"].queryset = (
            Book.objects.filter(is_active=True).order_by("title")
        )
        if not self.is_bound:
            from dashboard.models import LibrarySettings

            self.fields["due_date"].initial = timezone.localdate() + timedelta(
                days=LibrarySettings.load().loan_duration_days
            )

    def clean_due_date(self):
        value = self.cleaned_data.get("due_date")
        if value and value <= timezone.localdate():
            raise forms.ValidationError("Choose a due date after today.")
        return value


class ManualFineForm(StyledFormMixin, forms.Form):
    """A fine the staff add by hand, with no loan behind it."""

    amount = forms.DecimalField(
        max_digits=8,
        decimal_places=2,
        min_value=Decimal("1.00"),
        label="Amount (₹)",
        widget=forms.NumberInput(
            attrs={"min": "1", "step": "0.50", "placeholder": "0.00"}
        ),
    )
    reason = forms.CharField(
        max_length=200,
        label="Reason",
        widget=forms.TextInput(
            attrs={"placeholder": "e.g. Damaged cover, lost book, late desk return"}
        ),
    )

    def clean_reason(self):
        value = self.cleaned_data["reason"].strip()
        if not value:
            raise forms.ValidationError("Write a reason for the fine.")
        return value


class DemoCardForm(StyledFormMixin, forms.Form):
    """A pretend card form for the demo online fine payment.

    The values are checked and then thrown away. Nothing is saved or sent.
    """

    cardholder = forms.CharField(
        max_length=60,
        label="Name on card",
        widget=forms.TextInput(attrs={"placeholder": "Demo Student"}),
    )
    card_number = forms.CharField(
        max_length=19,
        label="Card number",
        widget=forms.TextInput(
            attrs={
                "placeholder": "4111 1111 1111 1111",
                "inputmode": "numeric",
                "autocomplete": "off",
            }
        ),
    )
    expiry = forms.CharField(
        max_length=5,
        label="Expiry (MM/YY)",
        widget=forms.TextInput(attrs={"placeholder": "12/28", "autocomplete": "off"}),
    )
    cvv = forms.CharField(
        max_length=3,
        label="CVV",
        widget=forms.TextInput(attrs={"placeholder": "123", "autocomplete": "off"}),
    )

    def clean_card_number(self):
        digits = self.cleaned_data["card_number"].replace(" ", "")
        if not (digits.isdigit() and len(digits) == 16):
            raise forms.ValidationError(
                "Enter 16 card digits. Any number works in this demo."
            )
        return digits

    def clean_expiry(self):
        value = self.cleaned_data["expiry"].strip()
        try:
            month_text, year_text = value.split("/")
            month, year = int(month_text), int(year_text)
        except ValueError:
            raise forms.ValidationError("Use MM/YY, for example 12/28.")
        if not 1 <= month <= 12:
            raise forms.ValidationError("The month must be between 01 and 12.")
        today = timezone.localdate()
        if (2000 + year, month) < (today.year, today.month):
            raise forms.ValidationError("This card has expired.")
        return f"{month:02d}/{year:02d}"

    def clean_cvv(self):
        value = self.cleaned_data["cvv"].strip()
        if not (value.isdigit() and len(value) == 3):
            raise forms.ValidationError("Enter the 3-digit CVV.")
        return value


class RequestBookForm(StyledFormMixin, forms.Form):
    note = forms.CharField(
        required=False,
        max_length=300,
        label="Note for the librarian",
        widget=forms.Textarea(
            attrs={"rows": 2, "placeholder": "Optional — e.g. needed for a seminar"}
        ),
    )


class RejectRequestForm(StyledFormMixin, forms.Form):
    note = forms.CharField(
        required=False,
        max_length=500,
        label="Reason (shared with the student)",
        widget=forms.Textarea(
            attrs={"rows": 2, "placeholder": "Optional reason for rejection"}
        ),
    )


class IssueFilterForm(StyledFormMixin, forms.Form):
    q = forms.CharField(
        required=False,
        label="Search",
        widget=forms.TextInput(
            attrs={"placeholder": "Student, title, ISBN or enrollment number"}
        ),
    )


def request_choices():
    return BookRequest.Status.choices
