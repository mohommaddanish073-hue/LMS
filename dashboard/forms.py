"""Administrator settings form."""

from django import forms

from accounts.forms import StyledFormMixin
from decimal import Decimal

from .models import LibrarySettings


class LibrarySettingsForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = LibrarySettings
        fields = [
            "library_name",
            "address",
            "contact_email",
            "contact_phone",
            "max_books_per_student",
            "loan_duration_days",
            "fine_per_day",
            "rules",
            "borrowing_policy",
        ]
        widgets = {
            "address": forms.Textarea(attrs={"rows": 2}),
            "rules": forms.Textarea(attrs={"rows": 6}),
            "borrowing_policy": forms.Textarea(attrs={"rows": 5}),
            "max_books_per_student": forms.NumberInput(attrs={"min": 1, "max": 10}),
            "loan_duration_days": forms.NumberInput(attrs={"min": 1, "max": 90}),
            "fine_per_day": forms.NumberInput(attrs={"min": 0, "step": "0.50"}),
        }
        help_texts = {
            "borrowing_policy": "Shown to students on the library policy page.",
            "fine_per_day": "Charged for every day a book is returned late.",
        }

    def clean_fine_per_day(self):
        amount = self.cleaned_data["fine_per_day"]
        if amount < Decimal("0"):
            raise forms.ValidationError("The fine cannot be negative.")
        return amount
