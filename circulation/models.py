"""Circulation models: requests, issues, fines and reservations."""

from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.urls import reverse
from django.utils import timezone

from books.models import Book


class BookRequest(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        CANCELLED = "cancelled", "Cancelled"

    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="book_requests",
    )
    book = models.ForeignKey(Book, on_delete=models.PROTECT, related_name="requests")
    status = models.CharField(
        max_length=12, choices=Status.choices, default=Status.PENDING, db_index=True
    )
    note = models.CharField(
        max_length=300, blank=True, help_text="Optional message from the student."
    )
    admin_note = models.TextField(blank=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="decided_requests",
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["student", "book"],
                condition=models.Q(status="pending"),
                name="unique_pending_request_per_student_book",
            )
        ]

    def __str__(self):
        return f"{self.student.full_name} → {self.book.title} ({self.get_status_display()})"

    @property
    def is_pending(self):
        return self.status == self.Status.PENDING

    @property
    def status_tone(self):
        return {
            "pending": "warning",
            "approved": "success",
            "rejected": "danger",
            "cancelled": "neutral",
        }.get(self.status, "neutral")

    @property
    def is_issued(self):
        return hasattr(self, "issue") and self.issue is not None


class BookIssue(models.Model):
    class Status(models.TextChoices):
        ISSUED = "issued", "Issued"
        RETURNED = "returned", "Returned"

    book = models.ForeignKey(Book, on_delete=models.PROTECT, related_name="issues")
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="issues",
    )
    request = models.OneToOneField(
        BookRequest,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="issue",
    )
    issue_date = models.DateField(default=timezone.localdate)
    due_date = models.DateField()
    return_date = models.DateField(null=True, blank=True)
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.ISSUED, db_index=True
    )
    issued_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="issued_books",
    )
    returned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="received_returns",
    )
    due_reminder_sent = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-issue_date", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["student", "book"],
                condition=models.Q(status="issued"),
                name="unique_active_issue_per_student_book",
            )
        ]
        indexes = [models.Index(fields=["status", "due_date"])]

    def __str__(self):
        return f"{self.book.title} — {self.student.full_name}"

    def clean(self):
        if self.due_date and self.issue_date and self.due_date < self.issue_date:
            raise ValidationError({"due_date": "Due date cannot be before the issue date."})

    # --- derived state ---------------------------------------------------
    @property
    def is_active(self):
        return self.status == self.Status.ISSUED

    @property
    def is_overdue(self):
        if self.status == self.Status.RETURNED:
            return bool(self.return_date and self.return_date > self.due_date)
        return self.due_date < timezone.localdate()

    @property
    def days_overdue(self):
        if self.status == self.Status.RETURNED:
            if self.return_date and self.return_date > self.due_date:
                return (self.return_date - self.due_date).days
            return 0
        return max((timezone.localdate() - self.due_date).days, 0)

    @property
    def days_remaining(self):
        if not self.is_active:
            return 0
        return (self.due_date - timezone.localdate()).days

    @property
    def is_due_soon(self):
        return self.is_active and 0 <= self.days_remaining <= 3

    @property
    def state_label(self):
        if not self.is_active:
            return "Returned late" if self.is_overdue else "Returned"
        if self.is_overdue:
            return f"Overdue by {self.days_overdue} day(s)"
        if self.is_due_soon:
            return f"Due in {self.days_remaining} day(s)"
        return f"Due {self.due_date:%d %b %Y}"

    @property
    def state_tone(self):
        if not self.is_active:
            return "danger" if self.is_overdue else "neutral"
        if self.is_overdue:
            return "danger"
        if self.is_due_soon:
            return "warning"
        return "success"

    @property
    def fine_amount(self):
        fine = getattr(self, "fine", None)
        return fine.amount if fine else 0

    @property
    def fine_is_paid(self):
        fine = getattr(self, "fine", None)
        return fine.is_paid if fine else False

    @property
    def estimated_fine(self):
        """Fine for an active loan if it were returned today."""
        if not self.is_active or not self.is_overdue:
            return 0
        from dashboard.models import LibrarySettings

        return self.days_overdue * LibrarySettings.load().fine_per_day


class Fine(models.Model):
    """A charge on a student account.

    A fine with no loan is a manual charge added by the library staff, for
    example for a damaged or lost book.
    """

    issue = models.OneToOneField(
        BookIssue,
        on_delete=models.CASCADE,
        related_name="fine",
        null=True,
        blank=True,
    )
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="fines"
    )
    amount = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    days_overdue = models.PositiveIntegerField(default=0)
    reason = models.CharField(
        max_length=200, blank=True, help_text="Why a manual fine was added."
    )
    is_paid = models.BooleanField(default=False, db_index=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="recorded_fines",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Fine #{self.pk} — {self.student.full_name} — ₹{self.amount}"

    @property
    def is_manual(self):
        return self.issue_id is None

    @property
    def title(self):
        """Book title for a late return, or the reason for a manual charge."""
        if self.issue_id:
            return self.issue.book.title
        return self.reason or "Manual charge"

    @property
    def payment_reference(self):
        """A demo payment reference, made from the paid date and the fine id."""
        if not self.is_paid or not self.paid_at:
            return ""
        return f"DEMO-{self.paid_at:%y%m%d}-{self.pk:04d}"

    @property
    def status_tone(self):
        return "success" if self.is_paid else "danger"

    @property
    def status_label(self):
        return "Paid" if self.is_paid else "Unpaid"


class Reservation(models.Model):
    """Waiting list for books whose copies are all issued."""

    class Status(models.TextChoices):
        WAITING = "waiting", "Waiting"
        READY = "ready", "Ready to collect"
        FULFILLED = "fulfilled", "Fulfilled"
        CANCELLED = "cancelled", "Cancelled"

    book = models.ForeignKey(
        Book, on_delete=models.CASCADE, related_name="reservations"
    )
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reservations"
    )
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.WAITING, db_index=True
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["book", "student"],
                condition=models.Q(status__in=["waiting", "ready"]),
                name="unique_open_reservation_per_student_book",
            )
        ]

    def __str__(self):
        return f"{self.student.full_name} waiting for {self.book.title}"

    @property
    def position(self):
        if self.status != self.Status.WAITING:
            return None
        return (
            Reservation.objects.filter(
                book=self.book,
                status=self.Status.WAITING,
                created_at__lt=self.created_at,
            ).count()
            + 1
        )

    @property
    def status_tone(self):
        return {
            "waiting": "warning",
            "ready": "success",
            "fulfilled": "neutral",
            "cancelled": "neutral",
        }.get(self.status, "neutral")


def default_due_date():
    """Fallback due date used by forms before settings are consulted."""
    return timezone.localdate() + timedelta(days=14)


def default_due_date_from_settings():
    from dashboard.models import LibrarySettings

    return timezone.localdate() + timedelta(
        days=LibrarySettings.load().loan_duration_days
    )


def notification_url_for_student():
    return reverse("student_my_books")
