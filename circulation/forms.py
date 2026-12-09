"""Forms used by the circulation desk and by students."""

from datetime import timedelta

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
