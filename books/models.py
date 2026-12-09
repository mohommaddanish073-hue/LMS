"""Catalogue models: categories and books."""

import uuid
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import (
    FileExtensionValidator,
    MaxValueValidator,
    MinValueValidator,
)
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify

ALLOWED_COVER_EXTENSIONS = ["jpg", "jpeg", "png", "webp"]
MAX_COVER_SIZE = 4 * 1024 * 1024  # 4 MB


def validate_cover_size(image):
    if image.size > MAX_COVER_SIZE:
        raise ValidationError("Cover images must be smaller than 4 MB.")


def book_cover_path(instance, filename):
    extension = Path(filename).suffix.lower() or ".jpg"
    return f"book_covers/{timezone.now():%Y/%m}/{uuid.uuid4().hex}{extension}"


def validate_isbn(value):
    """Accept ISBN-10 / ISBN-13 (hyphens and spaces allowed)."""
    cleaned = value.replace("-", "").replace(" ", "")
    if not cleaned.isdigit() or len(cleaned) not in (10, 13):
        raise ValidationError("Enter a valid ISBN-10 or ISBN-13 (10 or 13 digits).")


class Category(models.Model):
    name = models.CharField(max_length=80, unique=True)
    slug = models.SlugField(max_length=90, unique=True, blank=True)
    description = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "Categories"
        ordering = ["name"]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            base_slug = slugify(self.name) or uuid.uuid4().hex[:8]
            slug = base_slug
            counter = 2
            while Category.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f"{base_slug}-{counter}"
                counter += 1
            self.slug = slug
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("admin_categories")

    @property
    def book_count(self):
        return self.books.filter(is_active=True).count()


class Book(models.Model):
    title = models.CharField(max_length=200, db_index=True)
    author = models.CharField(max_length=150, db_index=True)
    isbn = models.CharField(
        max_length=20, unique=True, validators=[validate_isbn]
    )
    category = models.ForeignKey(
        Category, on_delete=models.PROTECT, related_name="books"
    )
    publisher = models.CharField(max_length=150, blank=True)
    publication_year = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(1400), MaxValueValidator(2100)],
    )
    description = models.TextField(blank=True)
    cover = models.ImageField(
        upload_to=book_cover_path,
        blank=True,
        validators=[
            FileExtensionValidator(ALLOWED_COVER_EXTENSIONS),
            validate_cover_size,
        ],
        help_text="JPG, PNG or WEBP up to 4 MB.",
    )
    total_quantity = models.PositiveIntegerField(
        default=1, validators=[MinValueValidator(1), MaxValueValidator(999)]
    )
    available_quantity = models.PositiveIntegerField(default=1)
    shelf_number = models.CharField(max_length=40, blank=True)
    is_active = models.BooleanField(
        default=True, help_text="Archived books stay in history but leave the catalogue."
    )
    added_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="added_books",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["title"]
        indexes = [models.Index(fields=["title", "author"])]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("admin_books")

    def clean(self):
        super().clean()
        if self.available_quantity > self.total_quantity:
            raise ValidationError(
                {"available_quantity": "Available copies cannot exceed total copies."}
            )

    @property
    def is_available(self):
        return self.available_quantity > 0

    @property
    def active_issue_count(self):
        return self.issues.filter(status="issued").count()

    @property
    def availability_label(self):
        if not self.is_active:
            return "Archived"
        if self.available_quantity <= 0:
            return "All copies issued"
        if self.available_quantity <= 2:
            return f"Only {self.available_quantity} left"
        return f"{self.available_quantity} available"

    @property
    def availability_tone(self):
        if not self.is_active:
            return "neutral"
        if self.available_quantity <= 0:
            return "danger"
        if self.available_quantity <= 2:
            return "warning"
        return "success"

    @property
    def cover_initial(self):
        return self.title[:1].upper()
