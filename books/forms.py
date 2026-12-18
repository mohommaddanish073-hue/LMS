"""Catalogue forms."""

from django import forms
from django.core.exceptions import ValidationError

from accounts.forms import StyledFormMixin

from .models import Book, Category


class CategoryForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Category
        fields = ["name", "description"]
        widgets = {
            "description": forms.Textarea(
                attrs={"rows": 3, "placeholder": "Short description (optional)"}
            )
        }

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        qs = Category.objects.filter(name__iexact=name)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise ValidationError("A category with this name already exists.")
        return name


class BookForm(StyledFormMixin, forms.ModelForm):
    cover_from_gallery = forms.ChoiceField(
        required=False,
        label="Reuse a cover from the gallery",
        help_text="Pick an existing cover, or upload a new image below. A new upload wins.",
    )

    class Meta:
        model = Book
        fields = [
            "title",
            "author",
            "isbn",
            "category",
            "publisher",
            "publication_year",
            "shelf_number",
            "total_quantity",
            "description",
            "cover",
        ]
        widgets = {
            "description": forms.Textarea(
                attrs={"rows": 4, "placeholder": "Summary shown on the book page"}
            ),
            "publication_year": forms.NumberInput(attrs={"min": 1400, "max": 2100}),
            "total_quantity": forms.NumberInput(attrs={"min": 1, "max": 999}),
        }
        help_texts = {
            "isbn": "ISBN-10 or ISBN-13. Hyphens are allowed.",
            "total_quantity": "Total copies owned. Available copies update automatically.",
            "shelf_number": "e.g. CS-A3-12",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        choices = [("", "No gallery cover")]
        seen = set()
        rows = (
            Book.objects.exclude(cover="")
            .exclude(cover__isnull=True)
            .order_by("title")
            .values_list("cover", "title")
        )
        for path, title in rows:
            if path in seen:
                continue
            seen.add(path)
            choices.append((path, title))
        self.fields["cover_from_gallery"].choices = choices

    def clean_isbn(self):
        isbn = self.cleaned_data["isbn"].strip().upper()
        qs = Book.objects.filter(isbn__iexact=isbn)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise ValidationError("A book with this ISBN already exists.")
        return isbn

    def clean_total_quantity(self):
        total = self.cleaned_data["total_quantity"]
        if self.instance.pk:
            active = self.instance.issues.filter(status="issued").count()
            if total < active:
                raise ValidationError(
                    f"{active} copies are currently on loan; total copies cannot be "
                    f"lower than that."
                )
        return total

    def save(self, commit=True):
        book = super().save(commit=False)
        active = book.issues.filter(status="issued").count() if book.pk else 0
        book.available_quantity = max(book.total_quantity - active, 0)
        chosen_cover = self.cleaned_data.get("cover_from_gallery")
        uploaded = self.files.get("cover") if self.is_bound else None
        if chosen_cover and not uploaded:
            book.cover.name = chosen_cover
        if commit:
            book.save()
        return book
