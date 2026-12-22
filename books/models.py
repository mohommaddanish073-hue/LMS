"""Catalogue models: categories and books, plus generated cover images."""
import uuid
from io import BytesIO
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.validators import FileExtensionValidator, MaxValueValidator, MinValueValidator
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify
from PIL import Image, ImageDraw, ImageFont

ALLOWED_COVER_EXTENSIONS = ["jpg", "jpeg", "png", "webp"]
MAX_COVER_SIZE = 4 * 1024 * 1024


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
            slug, counter = base_slug, 2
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
    isbn = models.CharField(max_length=20, unique=True, validators=[validate_isbn])
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="books")
    publisher = models.CharField(max_length=150, blank=True)
    publication_year = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MinValueValidator(1400), MaxValueValidator(2100)]
    )
    description = models.TextField(blank=True)
    cover = models.ImageField(
        upload_to=book_cover_path, blank=True,
        validators=[FileExtensionValidator(ALLOWED_COVER_EXTENSIONS), validate_cover_size],
        help_text="JPG, PNG or WEBP up to 4 MB.",
    )
    total_quantity = models.PositiveIntegerField(default=1, validators=[MinValueValidator(1), MaxValueValidator(999)])
    available_quantity = models.PositiveIntegerField(default=1)
    shelf_number = models.CharField(max_length=40, blank=True)
    is_active = models.BooleanField(
        default=True, help_text="Archived books stay in history but leave the catalogue."
    )
    added_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="added_books",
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
            raise ValidationError({"available_quantity": "Available copies cannot exceed total copies."})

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
        return "danger" if self.available_quantity <= 0 else "warning" if self.available_quantity <= 2 else "success"

    @property
    def cover_initial(self):
        return self.title[:1].upper()


# --- Generated covers ------------------------------------------------------
COVER_SIZE = (600, 800)
COVER_FONTS = {
    True: [
        r"C:\Windows\Fonts\georgiab.ttf", r"C:\Windows\Fonts\segoeuib.ttf", r"C:\Windows\Fonts\arialbd.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ],
    False: [
        r"C:\Windows\Fonts\georgia.ttf", r"C:\Windows\Fonts\segoeui.ttf", r"C:\Windows\Fonts\arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ],
}


def _font(size, bold=True):
    for path in COVER_FONTS[bold]:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _wrap(draw, text, font, max_width):
    lines, line = [], ""
    for word in text.split():
        candidate = f"{line} {word}".strip()
        if draw.textlength(candidate, font=font) <= max_width:
            line = candidate
        else:
            if line:
                lines.append(line)
            line = word
    if line:
        lines.append(line)
    return lines or [""]


def render_cover(title, author, library_name="VIT(Pune) Library"):
    """Return PNG bytes for a cover card."""
    width, height = COVER_SIZE
    image = Image.new("RGB", COVER_SIZE, (16, 35, 58))
    draw = ImageDraw.Draw(image)
    for y in range(height):
        ratio = y / (height - 1)
        colour = tuple(int(start + (end - start) * ratio) for start, end in zip((29, 53, 87), (16, 35, 58)))
        draw.line([(0, y), (width, y)], fill=colour)
    draw.rectangle([26, 26, width - 27, height - 27], outline=(196, 154, 92), width=3)
    draw.rectangle([40, 40, width - 41, height - 41], outline=(90, 112, 140), width=1)
    draw.text((width / 2, 78), library_name.upper(), font=_font(19), fill=(196, 154, 92), anchor="ma")
    draw.line([(110, 112), (width - 110, 112)], fill=(196, 154, 92), width=2)

    title_font = _font(46)
    title_lines = _wrap(draw, title, title_font, width - 150)
    if len(title_lines) > 4:
        title_font = _font(38)
        title_lines = _wrap(draw, title, title_font, width - 150)
    line_height = int(title_font.size * 1.28)
    y = max(200, int(height / 2 - line_height * len(title_lines) / 2) - 20)
    for line in title_lines:
        draw.text((width / 2, y), line, font=title_font, fill=(243, 238, 228), anchor="ma")
        y += line_height

    y += 24
    draw.line([(width / 2 - 46, y), (width / 2 + 46, y)], fill=(196, 154, 92), width=3)
    y += 30
    author_font = _font(26, bold=False)
    for line in _wrap(draw, author, author_font, width - 170)[:2]:
        draw.text((width / 2, y), line, font=author_font, fill=(196, 208, 220), anchor="ma")
        y += int(author_font.size * 1.35)
    draw.text((width / 2, height - 84), "LIBRARY COLLECTION", font=_font(15), fill=(140, 160, 184), anchor="ma")

    buffer = BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()


def save_generated_cover(book, library_name="VIT(Pune) Library"):
    """Draw and store a cover for a book that has none."""
    data = render_cover(book.title, book.author, library_name)
    stem = Path(str(book.isbn) or f"book-{book.pk}").stem or f"book-{book.pk}"
    book.cover.save(f"{stem}.png", ContentFile(data), save=True)
    return book.cover
