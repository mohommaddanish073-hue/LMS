"""Give every book without a cover a generated cover image."""

from django.core.management.base import BaseCommand
from django.db.models import Q

from books.covers import save_generated_cover
from books.models import Book
from dashboard.models import LibrarySettings


class Command(BaseCommand):
    help = "Generate a cover image for every book that has none."

    def handle(self, *args, **options):
        library_name = LibrarySettings.load().library_name
        books = Book.objects.filter(Q(cover="") | Q(cover__isnull=True))
        count = 0
        for book in books:
            save_generated_cover(book, library_name)
            count += 1
        self.stdout.write(
            self.style.SUCCESS(f"Generated covers for {count} book(s).")
        )
