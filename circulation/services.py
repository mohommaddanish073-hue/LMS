"""Every state-changing library operation lives here.

Each function runs inside a database transaction, locks the rows it mutates and
keeps the audit trail (activity log + notifications) in sync.
"""

from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from books.models import Book
from dashboard.models import LibrarySettings
from notifications.models import ActivityLog, notify

from .models import BookIssue, BookRequest, Fine, Reservation


def student_label(student):
    profile = getattr(student, "student_profile", None)
    return f"{student.full_name} ({profile.student_id})" if profile else student.full_name


def _quantize(amount):
    return Decimal(amount).quantize(Decimal("0.01"))


# ---------------------------------------------------------------------------
# Requests
# ---------------------------------------------------------------------------
def create_request(*, student, book, note=""):
    settings_obj = LibrarySettings.load()
    if not book.is_active:
        raise ValidationError("This book is not part of the active catalogue.")
    if not book.is_available:
        raise ValidationError(
            "No copies are available right now. Join the waiting list instead."
        )
    if BookRequest.objects.filter(
        student=student, book=book, status=BookRequest.Status.PENDING
    ).exists():
        raise ValidationError("You already have a pending request for this book.")
    if BookIssue.objects.filter(
        student=student, book=book, status=BookIssue.Status.ISSUED
    ).exists():
        raise ValidationError("You already have this book on loan.")

    open_loans = BookIssue.objects.filter(
        student=student, status=BookIssue.Status.ISSUED
    ).count()
    pending = BookRequest.objects.filter(
        student=student, status=BookRequest.Status.PENDING
    ).count()
    if open_loans + pending >= settings_obj.max_books_per_student:
        raise ValidationError(
            f"You have reached the borrowing limit of "
            f"{settings_obj.max_books_per_student} books."
        )

    request_obj = BookRequest.objects.create(
        student=student, book=book, note=note.strip()[:300]
    )
    ActivityLog.record(
        student,
        "Request submitted",
        f"{student.full_name} requested '{book.title}'.",
        book.title,
    )
    return request_obj


@transaction.atomic
def approve_request(*, request_obj, staff, note=""):
    """Approve a request and issue the copy in the same step.

    Returns ``(request_obj, issue)``. The stock count drops immediately, so the
    loan appears in the staff issue list and in the student's My books page at
    once.
    """
    request_obj = BookRequest.objects.select_for_update().get(pk=request_obj.pk)
    if request_obj.status != BookRequest.Status.PENDING:
        raise ValidationError("Only pending requests can be approved.")

    settings_obj = LibrarySettings.load()
    book = Book.objects.select_for_update().get(pk=request_obj.book_id)
    if not book.is_active or book.available_quantity < 1:
        raise ValidationError(
            "No copy is currently available. Reject the request or add copies first."
        )

    student = request_obj.student
    if not student.is_active:
        raise ValidationError("The student account is deactivated.")
    if BookIssue.objects.filter(
        student=student, book=book, status=BookIssue.Status.ISSUED
    ).exists():
        raise ValidationError("The student already has this title on loan.")
    open_loans = BookIssue.objects.filter(
        student=student, status=BookIssue.Status.ISSUED
    ).count()
    if open_loans >= settings_obj.max_books_per_student:
        raise ValidationError(
            f"The student has reached the borrowing limit of "
            f"{settings_obj.max_books_per_student} books."
        )

    today = timezone.localdate()
    due = today + timedelta(days=settings_obj.loan_duration_days)
    issue = BookIssue.objects.create(
        book=book,
        student=student,
        request=request_obj,
        issue_date=today,
        due_date=due,
        issued_by=staff,
    )
    Book.objects.filter(pk=book.pk).update(
        available_quantity=F("available_quantity") - 1
    )

    request_obj.status = BookRequest.Status.APPROVED
    request_obj.decided_by = staff
    request_obj.decided_at = timezone.now()
    request_obj.admin_note = note.strip()
    request_obj.save(
        update_fields=["status", "decided_by", "decided_at", "admin_note", "updated_at"]
    )
    Reservation.objects.filter(
        book=book,
        student=student,
        status__in=[Reservation.Status.WAITING, Reservation.Status.READY],
    ).update(status=Reservation.Status.FULFILLED, updated_at=timezone.now())

    notify(
        student,
        "Request approved",
        f"Your request for '{book.title}' was approved and the book was issued "
        f"to you. Please return it by {due:%d %b %Y}.",
        "issue",
        "/student/my-books/",
    )
    ActivityLog.record(
        staff,
        "Request approved",
        f"Approved {student.full_name}'s request for '{book.title}' and issued a "
        f"copy. Due {due}.",
        book.title,
    )
    return request_obj, issue


@transaction.atomic
def reject_request(*, request_obj, staff, note=""):
    request_obj = BookRequest.objects.select_for_update().get(pk=request_obj.pk)
    if request_obj.status != BookRequest.Status.PENDING:
        raise ValidationError("Only pending requests can be rejected.")
    request_obj.status = BookRequest.Status.REJECTED
    request_obj.decided_by = staff
    request_obj.decided_at = timezone.now()
    request_obj.admin_note = note.strip()
    request_obj.save(
        update_fields=["status", "decided_by", "decided_at", "admin_note", "updated_at"]
    )
    reason = f" Reason: {note.strip()}" if note.strip() else ""
    notify(
        request_obj.student,
        "Request rejected",
        f"Your request for '{request_obj.book.title}' was not approved.{reason}",
        "request",
        "/student/requests/",
    )
    ActivityLog.record(
        staff,
        "Request rejected",
        f"Rejected {request_obj.student.full_name}'s request for "
        f"'{request_obj.book.title}'.",
        request_obj.book.title,
    )
    return request_obj


@transaction.atomic
def cancel_request(*, request_obj, student):
    request_obj = BookRequest.objects.select_for_update().get(pk=request_obj.pk)
    if request_obj.student_id != student.pk:
        raise ValidationError("You can only cancel your own requests.")
    if request_obj.status != BookRequest.Status.PENDING:
        raise ValidationError("Only pending requests can be cancelled.")
    request_obj.status = BookRequest.Status.CANCELLED
    request_obj.save(update_fields=["status", "updated_at"])
    ActivityLog.record(
        student,
        "Request cancelled",
        f"{student.full_name} cancelled the request for '{request_obj.book.title}'.",
        request_obj.book.title,
    )
    return request_obj


def cancel_open_requests_for_book(book, actor):
    """Cancel pending requests when a title is archived."""
    pending = BookRequest.objects.filter(
        book=book, status=BookRequest.Status.PENDING
    ).select_related("student")
    count = 0
    for request_obj in pending:
        request_obj.status = BookRequest.Status.CANCELLED
        request_obj.admin_note = "The title was archived by the library."
        request_obj.save(update_fields=["status", "admin_note", "updated_at"])
        notify(
            request_obj.student,
            "Request cancelled",
            f"'{book.title}' was archived by the library, so your request was "
            f"cancelled.",
            "request",
            "/student/requests/",
        )
        count += 1
    if count:
        ActivityLog.record(
            actor,
            "Requests cancelled",
            f"{count} pending request(s) cancelled for archived title '{book.title}'.",
            book.title,
        )
    return count


# ---------------------------------------------------------------------------
# Issue and return
# ---------------------------------------------------------------------------
@transaction.atomic
def issue_book(*, book_id, student, staff, due_date=None, request_obj=None):
    settings_obj = LibrarySettings.load()
    book = Book.objects.select_for_update().get(pk=book_id)

    if not student.is_active:
        raise ValidationError("This student account is deactivated.")
    if not book.is_active:
        raise ValidationError("This title is archived and cannot be issued.")
    if book.available_quantity < 1:
        raise ValidationError("No copies of this book are available right now.")
    if BookIssue.objects.filter(
        student=student, book=book, status=BookIssue.Status.ISSUED
    ).exists():
        raise ValidationError(
            f"{student.full_name} already has an active loan of this title."
        )

    open_loans = BookIssue.objects.filter(
        student=student, status=BookIssue.Status.ISSUED
    ).count()
    if open_loans >= settings_obj.max_books_per_student:
        raise ValidationError(
            f"Borrowing limit reached: {settings_obj.max_books_per_student} books "
            f"per student."
        )

    today = timezone.localdate()
    due = due_date or today + timedelta(days=settings_obj.loan_duration_days)
    if due <= today:
        raise ValidationError("The due date must be after today.")

    issue = BookIssue.objects.create(
        book=book,
        student=student,
        request=request_obj,
        issue_date=today,
        due_date=due,
        issued_by=staff,
    )
    Book.objects.filter(pk=book.pk).update(
        available_quantity=F("available_quantity") - 1
    )

    if request_obj is not None:
        BookRequest.objects.filter(pk=request_obj.pk).update(
            status=BookRequest.Status.APPROVED,
            decided_by=staff,
            decided_at=timezone.now(),
            updated_at=timezone.now(),
        )
    Reservation.objects.filter(
        book=book,
        student=student,
        status__in=[Reservation.Status.WAITING, Reservation.Status.READY],
    ).update(status=Reservation.Status.FULFILLED, updated_at=timezone.now())

    notify(
        student,
        "Book issued",
        f"'{book.title}' has been issued to you. Please return it by "
        f"{due:%d %b %Y}.",
        "issue",
        "/student/my-books/",
    )
    ActivityLog.record(
        staff,
        "Book issued",
        f"Issued '{book.title}' to {student_label(student)}. Due {due}.",
        book.title,
    )
    return issue


@transaction.atomic
def change_due_date(*, issue, new_due_date, staff):
    """Give an active loan a new due date.

    Extending a loan clears the overdue fine that was accruing and lets the
    due-soon reminder run again for the new date.
    """
    issue = BookIssue.objects.select_for_update().get(pk=issue.pk)
    if issue.status != BookIssue.Status.ISSUED:
        raise ValidationError("Only an active loan can get a new due date.")

    today = timezone.localdate()
    if new_due_date < issue.issue_date:
        raise ValidationError("The due date cannot be before the issue date.")
    if new_due_date < today:
        raise ValidationError("Choose today or a later date.")
    if new_due_date == issue.due_date:
        raise ValidationError("That is already the due date.")

    old_due = issue.due_date
    issue.due_date = new_due_date
    issue.due_reminder_sent = False
    issue.save(update_fields=["due_date", "due_reminder_sent", "updated_at"])

    if new_due_date >= today:
        Fine.objects.filter(issue=issue, is_paid=False).delete()

    notify(
        issue.student,
        "Due date changed",
        f"The due date for '{issue.book.title}' is now "
        f"{new_due_date:%d %b %Y} (was {old_due:%d %b %Y}).",
        "due",
        "/student/my-books/",
    )
    ActivityLog.record(
        staff,
        "Due date changed",
        f"'{issue.book.title}' held by {student_label(issue.student)}: due "
        f"{old_due} changed to {new_due_date}.",
        issue.book.title,
    )
    return issue


@transaction.atomic
def return_book(*, issue, staff):
    issue = BookIssue.objects.select_for_update().get(pk=issue.pk)
    if issue.status == BookIssue.Status.RETURNED:
        raise ValidationError("This loan has already been returned.")

    settings_obj = LibrarySettings.load()
    today = timezone.localdate()

    issue.return_date = today
    issue.status = BookIssue.Status.RETURNED
    issue.returned_to = staff
    issue.save(update_fields=["return_date", "status", "returned_to", "updated_at"])

    book = Book.objects.select_for_update().get(pk=issue.book_id)
    book.available_quantity = min(book.available_quantity + 1, book.total_quantity)
    book.save(update_fields=["available_quantity", "updated_at"])

    fine = None
    if today > issue.due_date:
        days = (today - issue.due_date).days
        amount = _quantize(settings_obj.fine_per_day * days)
        fine, _created = Fine.objects.update_or_create(
            issue=issue,
            defaults={
                "student": issue.student,
                "amount": amount,
                "days_overdue": days,
                "is_paid": False,
            },
        )
        notify(
            issue.student,
            "Fine generated",
            f"'{book.title}' was returned {days} day(s) late. A fine of "
            f"₹{amount} is now payable at the desk.",
            "fine",
            "/student/history/",
        )
    else:
        # Drop any unpaid fine that was accruing while the book was out.
        Fine.objects.filter(issue=issue, is_paid=False).delete()

    notify(
        issue.student,
        "Book returned",
        f"'{book.title}' was received by the library on {today:%d %b %Y}.",
        "return",
        "/student/history/",
    )
    ActivityLog.record(
        staff,
        "Book returned",
        f"Received '{book.title}' from {student_label(issue.student)}."
        + (f" Fine ₹{fine.amount} ({fine.days_overdue} days late)." if fine else ""),
        book.title,
    )
    promote_next_reservation(book)
    return issue, fine


def promote_next_reservation(book):
    if book.available_quantity < 1:
        return None
    reservation = (
        Reservation.objects.filter(book=book, status=Reservation.Status.WAITING)
        .select_related("student")
        .order_by("created_at")
        .first()
    )
    if not reservation:
        return None
    reservation.status = Reservation.Status.READY
    reservation.save(update_fields=["status", "updated_at"])
    notify(
        reservation.student,
        "Reserved book available",
        f"'{book.title}' is now available for you. Collect it from the desk "
        f"within 48 hours.",
        "system",
        "/student/my-books/",
    )
    return reservation


# ---------------------------------------------------------------------------
# Fines
# ---------------------------------------------------------------------------
@transaction.atomic
def add_manual_fine(*, student, amount, reason, staff):
    """Add a fine that is not tied to a loan, e.g. for a damaged book."""
    amount = _quantize(amount)
    reason = reason.strip()
    if amount <= 0:
        raise ValidationError("Enter an amount above zero.")
    if not reason:
        raise ValidationError("Write a reason for the fine.")

    fine = Fine.objects.create(
        student=student,
        amount=amount,
        days_overdue=0,
        reason=reason[:200],
        recorded_by=staff,
    )
    notify(
        student,
        "Fine added",
        f"A fine of ₹{amount} was added to your account: {fine.reason}. "
        f"Pay it at the library desk.",
        "fine",
        "/student/history/",
    )
    ActivityLog.record(
        staff,
        "Fine added",
        f"Added a ₹{amount} fine to {student_label(student)}: {fine.reason}.",
        f"Fine #{fine.pk}",
    )
    return fine


@transaction.atomic
def pay_fine_online(*, fine, student):
    """Settle a student's fine through the demo online payment page.

    This is a demonstration only. No payment gateway is contacted and no card
    details are stored.
    """
    fine = Fine.objects.select_for_update().select_related("student").get(pk=fine.pk)
    if fine.student_id != student.pk:
        raise ValidationError("You can only pay your own fines.")
    if fine.is_paid:
        raise ValidationError("This fine is already paid.")

    fine.is_paid = True
    fine.paid_at = timezone.now()
    fine.recorded_by = student
    fine.save(update_fields=["is_paid", "paid_at", "recorded_by", "updated_at"])
    notify(
        student,
        "Fine paid online",
        f"Your fine of ₹{fine.amount} was paid through the demo online payment. "
        f"Reference {fine.payment_reference}.",
        "fine",
        "/student/history/",
    )
    ActivityLog.record(
        student,
        "Fine paid online",
        f"{student.full_name} paid ₹{fine.amount} with the demo online payment "
        f"(reference {fine.payment_reference}).",
        f"Fine #{fine.pk}",
    )
    return fine


@transaction.atomic
def mark_fine_paid(*, fine, staff):
    fine = Fine.objects.select_for_update().get(pk=fine.pk)
    if fine.is_paid:
        raise ValidationError("This fine has already been marked as paid.")
    fine.is_paid = True
    fine.paid_at = timezone.now()
    fine.recorded_by = staff
    fine.save(update_fields=["is_paid", "paid_at", "recorded_by", "updated_at"])
    notify(
        fine.student,
        "Fine payment recorded",
        f"Your fine of ₹{fine.amount} has been recorded as paid. Thank you.",
        "fine",
        "/student/history/",
    )
    ActivityLog.record(
        staff,
        "Fine paid",
        f"Recorded ₹{fine.amount} fine payment from {fine.student.full_name}.",
        f"Fine #{fine.pk}",
    )
    return fine


# ---------------------------------------------------------------------------
# Reservations
# ---------------------------------------------------------------------------
@transaction.atomic
def reserve_book(*, student, book):
    if book.is_available:
        raise ValidationError(
            "Copies are available now — request the book instead of reserving it."
        )
    if not book.is_active:
        raise ValidationError("This title is not available for reservation.")
    existing = Reservation.objects.filter(
        book=book,
        student=student,
        status__in=[Reservation.Status.WAITING, Reservation.Status.READY],
    ).first()
    if existing:
        raise ValidationError("You are already on the waiting list for this book.")
    reservation = Reservation.objects.create(book=book, student=student)
    ActivityLog.record(
        student,
        "Reservation placed",
        f"{student.full_name} joined the waiting list for '{book.title}'.",
        book.title,
    )
    return reservation


@transaction.atomic
def cancel_reservation(*, reservation, student):
    reservation = Reservation.objects.select_for_update().get(pk=reservation.pk)
    if reservation.student_id != student.pk:
        raise ValidationError("You can only cancel your own reservations.")
    if reservation.status not in (
        Reservation.Status.WAITING,
        Reservation.Status.READY,
    ):
        raise ValidationError("This reservation is already closed.")
    reservation.status = Reservation.Status.CANCELLED
    reservation.save(update_fields=["status", "updated_at"])
    return reservation


# ---------------------------------------------------------------------------
# Background-ish state maintenance
# ---------------------------------------------------------------------------
def refresh_overdues():
    """Create/refresh fines for overdue loans and send due reminders.

    Safe to call repeatedly: fines are one-to-one with a loan and reminders are
    flagged once per loan.
    """
    settings_obj = LibrarySettings.load()
    today = timezone.localdate()
    created = 0

    overdue = (
        BookIssue.objects.filter(
            status=BookIssue.Status.ISSUED, due_date__lt=today
        )
        .select_related("book", "student", "fine")
    )
    for issue in overdue:
        days = (today - issue.due_date).days
        amount = _quantize(settings_obj.fine_per_day * days)
        fine, was_created = Fine.objects.get_or_create(
            issue=issue,
            defaults={
                "student": issue.student,
                "amount": amount,
                "days_overdue": days,
            },
        )
        if was_created:
            created += 1
            notify(
                issue.student,
                "Book overdue",
                f"'{issue.book.title}' is {days} day(s) overdue. Current fine: "
                f"₹{amount}.",
                "overdue",
                "/student/my-books/",
            )
            ActivityLog.record(
                None,
                "Overdue detected",
                f"'{issue.book.title}' held by {issue.student.full_name} is "
                f"{days} day(s) overdue.",
                issue.book.title,
            )
        elif not fine.is_paid and (
            fine.amount != amount or fine.days_overdue != days
        ):
            fine.amount = amount
            fine.days_overdue = days
            fine.save(update_fields=["amount", "days_overdue", "updated_at"])

    soon = today + timedelta(days=3)
    reminders = BookIssue.objects.filter(
        status=BookIssue.Status.ISSUED,
        due_date__gte=today,
        due_date__lte=soon,
        due_reminder_sent=False,
    ).select_related("book", "student")
    for issue in reminders:
        notify(
            issue.student,
            "Due soon",
            f"'{issue.book.title}' is due on {issue.due_date:%d %b %Y}. "
            f"Please return or renew it on time.",
            "due",
            "/student/my-books/",
        )
        issue.due_reminder_sent = True
        issue.save(update_fields=["due_reminder_sent", "updated_at"])

    return created
