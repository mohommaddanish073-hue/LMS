"""Book catalogue: student browsing plus administrator CRUD."""
from django.conf import settings
from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.permissions import admin_required, student_required
from circulation.models import BookIssue, BookRequest, Reservation
from circulation.services import cancel_open_requests_for_book
from notifications.models import ActivityLog

from .forms import BookForm, CategoryForm
from .models import Book, Category, save_generated_cover

PAGE_SIZE = 12
ORDERING = {"title": "title", "author": "author", "newest": "-created_at", "popular": "-borrow_count"}


def _cover_gallery():
    """Existing cover files that staff can reuse without a new upload."""
    gallery, seen = [], set()
    rows = (
        Book.objects.exclude(cover="").exclude(cover__isnull=True)
        .order_by("title").values_list("cover", "title")
    )
    for path, title in rows:
        if path not in seen:
            seen.add(path)
            gallery.append({"path": path, "title": title, "url": f"{settings.MEDIA_URL}{path}"})
    return gallery


def _back(request, fallback):
    target = request.POST.get("next", "")
    if target.startswith("/") and not target.startswith("//"):
        return redirect(target)
    return redirect(fallback)


@student_required
def student_library(request):
    books = Book.objects.filter(is_active=True).select_related("category").annotate(
        borrow_count=Count("issues", distinct=True)
    )
    query = request.GET.get("q", "").strip()
    category_slug = request.GET.get("category", "").strip()
    availability = request.GET.get("availability", "").strip()
    sort = request.GET.get("sort", "title")

    if query:
        books = books.filter(
            Q(title__icontains=query) | Q(author__icontains=query) | Q(isbn__icontains=query)
        )
    if category_slug:
        books = books.filter(category__slug=category_slug)
    if availability == "available":
        books = books.filter(available_quantity__gt=0)
    elif availability == "issued":
        books = books.filter(available_quantity=0)
    books = books.order_by(ORDERING.get(sort, "title"), "id")

    page_obj = Paginator(books, PAGE_SIZE).get_page(request.GET.get("page"))
    categories = Category.objects.annotate(available_books=Count("books", filter=Q(books__is_active=True)))
    return render(request, "library.html", {
        "page_obj": page_obj, "categories": categories, "query": query,
        "category_slug": category_slug, "availability": availability, "sort": sort,
        "total_results": page_obj.paginator.count,
    })


@student_required
def book_detail(request, pk):
    book = get_object_or_404(Book.objects.select_related("category"), pk=pk, is_active=True)
    related = Book.objects.filter(category=book.category, is_active=True).exclude(pk=book.pk).order_by(
        "-created_at"
    )[:3]
    return render(request, "book_detail.html", {
        "book": book,
        "related": related,
        "loan": BookIssue.objects.filter(
            student=request.user, book=book, status=BookIssue.Status.ISSUED
        ).first(),
        "pending_request": BookRequest.objects.filter(
            student=request.user, book=book, status=BookRequest.Status.PENDING
        ).first(),
        "reservation": Reservation.objects.filter(
            student=request.user, book=book,
            status__in=[Reservation.Status.WAITING, Reservation.Status.READY],
        ).first(),
        "waiting_count": Reservation.objects.filter(book=book, status=Reservation.Status.WAITING).count(),
    })


@admin_required
def admin_books(request):
    books = Book.objects.select_related("category").annotate(
        borrow_count=Count("issues", distinct=True),
        pending_requests=Count(
            "requests", filter=Q(requests__status=BookRequest.Status.PENDING), distinct=True
        ),
    )
    query = request.GET.get("q", "").strip()
    category_id = request.GET.get("category", "").strip()
    status = request.GET.get("status", "active")
    sort = request.GET.get("sort", "title")

    if status == "archived":
        books = books.filter(is_active=False)
    elif status != "all":
        status = "active"
        books = books.filter(is_active=True)
    if query:
        books = books.filter(
            Q(title__icontains=query) | Q(author__icontains=query)
            | Q(isbn__icontains=query) | Q(shelf_number__icontains=query)
        )
    if category_id.isdigit():
        books = books.filter(category_id=int(category_id))
    ordering = {**ORDERING, "stock": "-available_quantity"}
    books = books.order_by(ordering.get(sort, "title"), "id")
    page_obj = Paginator(books, 12).get_page(request.GET.get("page"))
    counts = {
        "active": Book.objects.filter(is_active=True).count(),
        "archived": Book.objects.filter(is_active=False).count(),
        "all": Book.objects.count(),
    }
    return render(request, "admin_books.html", {
        "page_obj": page_obj, "categories": Category.objects.all(), "query": query,
        "category_id": category_id, "status": status, "sort": sort, "counts": counts,
    })


@admin_required
def book_create(request):
    form = BookForm()
    if request.method == "POST":
        form = BookForm(request.POST, request.FILES)
        if form.is_valid():
            book = form.save(commit=False)
            book.added_by = request.user
            book.save()
            if not book.cover:
                from dashboard.models import LibrarySettings

                save_generated_cover(book, LibrarySettings.load().library_name)
            ActivityLog.record(
                request.user, "Book added",
                f"Added '{book.title}' by {book.author} ({book.total_quantity} copies).", book.title,
            )
            messages.success(request, f"“{book.title}” was added to the catalogue.")
            return redirect("admin_books")
    return render(request, "book_form.html", {
        "form": form, "gallery": _cover_gallery(),
        "heading": "Add a new book", "submit_label": "Add book",
    })


@admin_required
def book_update(request, pk):
    book = get_object_or_404(Book, pk=pk)
    form = BookForm(instance=book)
    if request.method == "POST":
        form = BookForm(request.POST, request.FILES, instance=book)
        if form.is_valid():
            book = form.save()
            ActivityLog.record(
                request.user, "Book updated",
                f"Updated '{book.title}' ({book.total_quantity} copies).", book.title,
            )
            messages.success(request, f"“{book.title}” was updated.")
            return redirect("admin_books")
    return render(request, "book_form.html", {
        "form": form, "gallery": _cover_gallery(), "book": book,
        "heading": f"Edit “{book.title}”", "submit_label": "Save changes",
    })


@admin_required
def book_delete(request, pk):
    book = get_object_or_404(Book, pk=pk)
    if request.method == "POST":
        if book.issues.filter(status=BookIssue.Status.ISSUED).exists():
            messages.error(
                request,
                "This book still has copies on loan. Mark those copies as returned "
                "before deleting the title.",
            )
            return redirect("admin_books")
        title = book.title
        with transaction.atomic():
            book.issues.all().delete()
            book.requests.all().delete()
            book.reservations.all().delete()
            book.delete()
        ActivityLog.record(
            request.user, "Book deleted",
            f"Deleted '{title}' and its borrowing records from the catalogue.", title,
        )
        messages.success(request, f"“{title}” was deleted with its borrowing records.")
        return redirect("admin_books")
    return render(request, "confirm.html", {
        "title": "Delete book",
        "message": (
            f"“{book.title}” will be removed permanently together with its borrowing history, "
            f"requests and waiting-list entries. This cannot be undone. Copies on loan must be "
            f"returned first."
        ),
        "confirm_label": "Delete book", "cancel_url": "admin_books", "danger": True,
    })


@admin_required
@require_POST
def book_adjust_stock(request, pk):
    """Add or remove one copy from the catalogue without opening the edit form."""
    book = get_object_or_404(Book, pk=pk)
    direction = request.POST.get("direction")
    active = book.issues.filter(status=BookIssue.Status.ISSUED).count()
    if direction == "add":
        if book.total_quantity >= 999:
            messages.error(request, "A title cannot have more than 999 copies.")
            return _back(request, "admin_books")
        delta, verb, past = 1, "Added", "added"
    elif direction == "remove":
        if book.total_quantity - 1 < active:
            messages.error(
                request,
                f"{active} cop{'y is' if active == 1 else 'ies are'} on loan. "
                f"Return them before you remove another copy.",
            )
            return _back(request, "admin_books")
        if book.total_quantity <= 1:
            messages.error(request, "A title must keep at least one copy. Delete the book instead.")
            return _back(request, "admin_books")
        delta, verb, past = -1, "Removed", "removed"
    else:
        messages.error(request, "Unknown stock action.")
        return _back(request, "admin_books")

    book.total_quantity += delta
    book.available_quantity = max(book.total_quantity - active, 0)
    book.save(update_fields=["total_quantity", "available_quantity", "updated_at"])
    ActivityLog.record(
        request.user, "Stock updated",
        f"{verb} one copy of '{book.title}' "
        f"({book.available_quantity} of {book.total_quantity} available).",
        book.title,
    )
    prep = "from" if delta < 0 else "to"
    messages.success(request, f"One copy {past} {prep} “{book.title}”. Now {book.total_quantity} in total.")
    return _back(request, "admin_books")


@admin_required
@require_POST
def book_archive(request, pk):
    book = get_object_or_404(Book, pk=pk)
    if book.is_active:
        if book.issues.filter(status=BookIssue.Status.ISSUED).exists():
            messages.error(request, "All copies must be returned before this title can be archived.")
            return redirect("admin_books")
        book.is_active = False
        book.save(update_fields=["is_active", "updated_at"])
        cancel_open_requests_for_book(book, request.user)
        ActivityLog.record(request.user, "Book archived", f"Archived '{book.title}'.", book.title)
        messages.success(request, f"“{book.title}” was archived and removed from the student catalogue.")
    else:
        book.is_active = True
        book.save(update_fields=["is_active", "updated_at"])
        ActivityLog.record(request.user, "Book restored", f"Restored '{book.title}'.", book.title)
        messages.success(request, f"“{book.title}” is available again.")
    return redirect("admin_books")


@admin_required
def admin_categories(request):
    query = request.GET.get("q", "").strip()
    categories = Category.objects.annotate(
        total_books=Count("books", distinct=True),
        available_books=Count("books", filter=Q(books__is_active=True), distinct=True),
    )
    if query:
        categories = categories.filter(name__icontains=query)
    return render(request, "admin_categories.html", {
        "categories": categories.order_by("name"), "query": query,
    })


@admin_required
def category_create(request):
    form = CategoryForm()
    if request.method == "POST":
        form = CategoryForm(request.POST)
        if form.is_valid():
            category = form.save()
            ActivityLog.record(
                request.user, "Category added", f"Created category '{category.name}'.", category.name
            )
            messages.success(request, f"Category “{category.name}” created.")
            return redirect("admin_categories")
    return render(request, "category_form.html", {
        "form": form, "heading": "New category", "submit_label": "Create category",
    })


@admin_required
def category_update(request, pk):
    category = get_object_or_404(Category, pk=pk)
    form = CategoryForm(instance=category)
    if request.method == "POST":
        form = CategoryForm(request.POST, instance=category)
        if form.is_valid():
            category = form.save()
            ActivityLog.record(
                request.user, "Category updated", f"Updated category '{category.name}'.", category.name
            )
            messages.success(request, "Category updated.")
            return redirect("admin_categories")
    return render(request, "category_form.html", {
        "form": form, "category": category,
        "heading": f"Edit “{category.name}”", "submit_label": "Save changes",
    })


@admin_required
def category_delete(request, pk):
    category = get_object_or_404(Category, pk=pk)
    if request.method == "POST":
        if category.books.exists():
            messages.error(
                request,
                "This category still has books assigned. Move or remove those books "
                "before deleting the category.",
            )
            return redirect("admin_categories")
        name = category.name
        category.delete()
        ActivityLog.record(request.user, "Category deleted", f"Deleted category '{name}'.", name)
        messages.success(request, f"Category “{name}” deleted.")
        return redirect("admin_categories")
    return render(request, "confirm.html", {
        "title": "Delete category",
        "message": f"“{category.name}” will be removed from the catalogue. "
                   f"Categories with books cannot be deleted.",
        "confirm_label": "Delete category", "cancel_url": "admin_categories", "danger": True,
    })
