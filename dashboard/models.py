"""Library-wide configuration that administrators can edit."""

from decimal import Decimal

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

DEFAULT_RULES = """1. Carry your student ID card at all times inside the library.
2. Maintain silence in the reading halls and discussion zones.
3. Books must be handled carefully; damage will be charged at replacement cost.
4. Mobile phones should be on silent mode. Calls must be taken outside.
5. Food and drinks are not permitted near the shelves or computer terminals.
6. Reference material must be read inside the library only.
7. Report lost books to the circulation desk immediately.
"""

DEFAULT_POLICY = """Students may borrow up to {max_books} books at a time for {days} days.
Renewals are granted at the desk when no other student is waiting for the title.
Reserved titles are held for 48 hours after the student is notified.
An overdue charge of ₹{fine} per day applies to every late return.
Outstanding fines must be cleared before borrowing new material.
Borrowing privileges are suspended while an account is deactivated.
"""


class LibrarySettings(models.Model):
    """Singleton row (pk=1) holding institution-level preferences."""

    library_name = models.CharField(max_length=120, default="VIT(Pune) Library")
    address = models.TextField(
        default="Knowledge Campus, Block B, University Road"
    )
    contact_email = models.EmailField(default="library@vitpune.ac.in")
    contact_phone = models.CharField(max_length=30, default="+91 98765 43210")
    max_books_per_student = models.PositiveIntegerField(
        default=3, validators=[MinValueValidator(1), MaxValueValidator(10)]
    )
    loan_duration_days = models.PositiveIntegerField(
        default=14, validators=[MinValueValidator(1), MaxValueValidator(90)]
    )
    fine_per_day = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        default=Decimal("5.00"),
        validators=[MinValueValidator(Decimal("0"))],
    )
    rules = models.TextField(default=DEFAULT_RULES)
    borrowing_policy = models.TextField(
        default=DEFAULT_POLICY.format(max_books=3, days=14, fine="5.00")
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Library settings"
        verbose_name_plural = "Library settings"

    def __str__(self):
        return self.library_name

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def load(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    @property
    def fine_display(self):
        return f"₹{self.fine_per_day:.2f}"
