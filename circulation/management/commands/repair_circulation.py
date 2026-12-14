"""Repair circulation records after earlier versions of the approval flow.

1. Approved requests that never became loans are issued now (one copy and one
   active loan per student and title).
2. Available copies are recalculated from total copies minus active loans.
"""

from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from books.models import Book
from circulation.models import BookIssue, BookRequest
from dashboard.models import LibrarySettings


class Command(BaseCommand):
    help = "Issue approved requests without a loan and recalculate available stock."

    @transaction.atomic
    def handle(self, *args, **options):
        settings_obj = LibrarySettings.load()
        today = timezone.localdate()
        created = 0

        approved = BookRequest.objects.filter(
            status=BookRequest.Status.APPROVED
        ).select_related("book", "student")

        for request_obj in approved:
            if getattr(request_obj, "issue", None) is not None:
                continue
            if BookIssue.objects.filter(
                student=request_obj.student,
                book=request_obj.book,
                status=BookIssue.Status.ISSUED,
            ).exists():
                continue

            book = Book.objects.select_for_update().get(pk=request_obj.book_id)
            if not book.is_active or book.available_quantity < 1:
                continue

            BookIssue.objects.create(
                book=book,
                student=request_obj.student,
                request=request_obj,
                issue_date=today,
                due_date=today + timedelta(days=settings_obj.loan_duration_days),
                issued_by=request_obj.decided_by,
            )
            Book.objects.filter(pk=book.pk).update(
                available_quantity=F("available_quantity") - 1
            )
            created += 1

        fixed = 0
        for book in Book.objects.all():
            active = BookIssue.objects.filter(
                book=book, status=BookIssue.Status.ISSUED
            ).count()
            expected = max(book.total_quantity - active, 0)
            if book.available_quantity != expected:
                Book.objects.filter(pk=book.pk).update(
                    available_quantity=expected
                )
                fixed += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Issued {created} approved request(s); fixed stock on {fixed} book(s)."
            )
        )
