"""Circulation desk (staff) and borrowing screens (students)."""
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.permissions import admin_required, student_required
from books.models import Book
from notifications.models import ActivityLog

from .forms import DemoCardForm, IssueBookForm, RejectRequestForm
from .models import BookIssue, BookRequest, Fine, Reservation
from .services import (
    approve_request,
    cancel_request,
    cancel_reservation,
    create_request,
    issue_book,
    mark_fine_paid,
    pay_fine_online,
    reject_request,
    reserve_book,
    return_book,
)

PAGE_SIZE = 12


def _apply_loan_search(queryset, query):
    if not query:
        return queryset
    return queryset.filter(
        Q(student__first_name__icontains=query) | Q(student__last_name__icontains=query)
        | Q(student__username__icontains=query)
        | Q(student__student_profile__enrollment_number__icontains=query)
        | Q(book__title__icontains=query) | Q(book__isbn__icontains=query)
    )


def _redirect_back(request, fallback):
    target = request.POST.get("next") or request.GET.get("next")
    if target and target.startswith("/") and not target.startswith("//"):
        return redirect(target)
    return redirect(fallback)


def _error_message(exc):
    return " ".join(exc.messages) if hasattr(exc, "messages") else str(exc)


@admin_required
def admin_requests(request):
    status = request.GET.get("status", "pending")
    if status not in {choice.value for choice in BookRequest.Status} and status != "all":
        status = "pending"
    requests_qs = BookRequest.objects.select_related(
        "book", "student", "student__student_profile", "decided_by"
    )
    if status != "all":
        requests_qs = requests_qs.filter(status=status)
    query = request.GET.get("q", "").strip()
    if query:
        requests_qs = requests_qs.filter(
            Q(student__first_name__icontains=query) | Q(student__last_name__icontains=query)
            | Q(student__username__icontains=query)
            | Q(student__student_profile__enrollment_number__icontains=query)
            | Q(book__title__icontains=query)
        )
    requests_qs = requests_qs.order_by("-created_at" if status != "pending" else "created_at")
    counts = {
        row["status"]: row["count"]
        for row in BookRequest.objects.values("status").annotate(count=Count("id"))
    }
    counts["all"] = BookRequest.objects.count()
    open_statuses = [Reservation.Status.WAITING, Reservation.Status.READY]
    return render(request, "admin_requests.html", {
        "page_obj": Paginator(requests_qs, PAGE_SIZE).get_page(request.GET.get("page")),
        "status": status, "query": query, "counts": counts, "reject_form": RejectRequestForm(),
        "reservations": Reservation.objects.filter(status__in=open_statuses)
        .select_related("book", "student").order_by("created_at")[:10],
        "open_reservations": Reservation.objects.filter(status__in=open_statuses).count(),
    })


@admin_required
@require_POST
def admin_approve_request(request, pk):
    book_request = get_object_or_404(BookRequest, pk=pk)
    try:
        _request, issue = approve_request(
            request_obj=book_request, staff=request.user, note=request.POST.get("note", "")
        )
    except ValidationError as exc:
        messages.error(request, _error_message(exc))
    else:
        messages.success(
            request,
            f"Approved and issued “{issue.book.title}” to {issue.student.full_name}. "
            f"Due {issue.due_date:%d %b %Y}.",
        )
    return _redirect_back(request, "admin_requests")


@admin_required
@require_POST
def admin_reject_request(request, pk):
    book_request = get_object_or_404(BookRequest, pk=pk)
    form = RejectRequestForm(request.POST)
    note = form.cleaned_data["note"] if form.is_valid() else ""
    try:
        reject_request(request_obj=book_request, staff=request.user, note=note)
    except ValidationError as exc:
        messages.error(request, _error_message(exc))
    else:
        messages.success(request, f"Rejected the request for “{book_request.book.title}”.")
    return _redirect_back(request, "admin_requests")


def _loan_counts(active, today):
    return {
        "overdue_count": active.filter(due_date__lt=today).count(),
        "due_today": active.filter(due_date=today).count(),
    }


@admin_required
def admin_issues(request):
    issues = BookIssue.objects.filter(status=BookIssue.Status.ISSUED).select_related(
        "book", "student", "student__student_profile", "fine", "issued_by"
    )
    query = request.GET.get("q", "").strip()
    issues = _apply_loan_search(issues, query).order_by("due_date", "id")
    today = timezone.localdate()
    active = BookIssue.objects.filter(status=BookIssue.Status.ISSUED)
    return render(request, "admin_issues.html", {
        "page_obj": Paginator(issues, PAGE_SIZE).get_page(request.GET.get("page")),
        "query": query, "active_count": active.count(), **_loan_counts(active, today),
    })


@admin_required
def admin_issue_create(request):
    initial = {}
    for key in ("student", "book"):
        if request.GET.get(key, "").isdigit():
            initial[key] = int(request.GET[key])
    form = IssueBookForm(initial=initial) if request.method == "GET" else IssueBookForm(request.POST)
    if request.method == "POST" and form.is_valid():
        try:
            issue = issue_book(
                book_id=form.cleaned_data["book"].pk, student=form.cleaned_data["student"],
                staff=request.user, due_date=form.cleaned_data["due_date"],
            )
        except ValidationError as exc:
            messages.error(request, _error_message(exc))
        else:
            messages.success(
                request,
                f"“{issue.book.title}” issued to {issue.student.full_name}. "
                f"Due {issue.due_date:%d %b %Y}.",
            )
            return redirect("admin_issues")
    return render(request, "issue_form.html", {"form": form})


@admin_required
def admin_returns(request):
    issues = BookIssue.objects.filter(status=BookIssue.Status.ISSUED).select_related(
        "book", "student", "student__student_profile", "fine"
    )
    query = request.GET.get("q", "").strip()
    issues = _apply_loan_search(issues, query).order_by("due_date", "id")
    today = timezone.localdate()
    active = BookIssue.objects.filter(status=BookIssue.Status.ISSUED)
    return render(request, "admin_returns.html", {
        "page_obj": Paginator(issues, PAGE_SIZE).get_page(request.GET.get("page")),
        "query": query, **_loan_counts(active, today),
        "returned_count": BookIssue.objects.filter(status=BookIssue.Status.RETURNED).count(),
    })


@admin_required
@require_POST
def admin_return_book(request, pk):
    issue = get_object_or_404(BookIssue, pk=pk)
    try:
        _issue, fine = return_book(issue=issue, staff=request.user)
    except ValidationError as exc:
        messages.error(request, _error_message(exc))
    else:
        if fine:
            messages.success(
                request,
                f"“{issue.book.title}” returned {fine.days_overdue} day(s) late. "
                f"Fine of ₹{fine.amount} recorded.",
            )
        else:
            messages.success(request, f"“{issue.book.title}” returned on time. No fine due.")
    return _redirect_back(request, "admin_returns")


@admin_required
def admin_return_history(request):
    issues = BookIssue.objects.filter(status=BookIssue.Status.RETURNED).select_related(
        "book", "student", "fine", "returned_to"
    )
    query = request.GET.get("q", "").strip()
    issues = _apply_loan_search(issues, query).order_by("-return_date", "-id")
    return render(request, "return_history.html", {
        "page_obj": Paginator(issues, PAGE_SIZE).get_page(request.GET.get("page")), "query": query,
    })


@admin_required
def admin_fines(request):
    status = request.GET.get("status", "unpaid")
    if status not in ("unpaid", "paid", "all"):
        status = "unpaid"
    fines = Fine.objects.select_related(
        "student", "student__student_profile", "issue", "issue__book", "recorded_by"
    )
    if status == "unpaid":
        fines = fines.filter(is_paid=False)
    elif status == "paid":
        fines = fines.filter(is_paid=True)
    query = request.GET.get("q", "").strip()
    if query:
        fines = fines.filter(
            Q(student__first_name__icontains=query) | Q(student__last_name__icontains=query)
            | Q(student__username__icontains=query)
            | Q(student__student_profile__enrollment_number__icontains=query)
            | Q(issue__book__title__icontains=query)
        )
    fines = fines.order_by("is_paid", "-created_at")
    totals = Fine.objects.aggregate(
        unpaid=Sum("amount", filter=Q(is_paid=False)), paid=Sum("amount", filter=Q(is_paid=True))
    )
    return render(request, "admin_fines.html", {
        "page_obj": Paginator(fines, PAGE_SIZE).get_page(request.GET.get("page")),
        "status": status, "query": query,
        "unpaid_total": totals["unpaid"] or 0, "paid_total": totals["paid"] or 0,
        "unpaid_count": Fine.objects.filter(is_paid=False).count(),
        "paid_count": Fine.objects.filter(is_paid=True).count(),
    })


@admin_required
@require_POST
def admin_fine_pay(request, pk):
    fine = get_object_or_404(Fine, pk=pk)
    try:
        mark_fine_paid(fine=fine, staff=request.user)
    except ValidationError as exc:
        messages.error(request, _error_message(exc))
    else:
        messages.success(request, f"Recorded ₹{fine.amount} payment from {fine.student.full_name}.")
    return _redirect_back(request, "admin_fines")


@student_required
def student_requests(request):
    status = request.GET.get("status", "all")
    if status not in {choice.value for choice in BookRequest.Status}:
        status = "all"
    requests_qs = BookRequest.objects.filter(student=request.user).select_related("book", "decided_by")
    if status != "all":
        requests_qs = requests_qs.filter(status=status)
    mine = BookRequest.objects.filter(student=request.user)
    counts = {row["status"]: row["count"] for row in mine.values("status").annotate(count=Count("id"))}
    counts["all"] = mine.count()
    return render(request, "requests.html", {
        "requests": requests_qs.order_by("-created_at"), "status": status, "counts": counts,
    })


@student_required
@require_POST
def student_request_book(request, pk):
    book = get_object_or_404(Book, pk=pk)
    try:
        create_request(student=request.user, book=book, note=request.POST.get("note", "").strip()[:300])
    except ValidationError as exc:
        messages.error(request, _error_message(exc))
    else:
        messages.success(
            request,
            f"Request submitted for “{book.title}”. You will be notified once the "
            f"librarian reviews it.",
        )
    return redirect("book_detail", pk=book.pk)


@student_required
@require_POST
def student_cancel_request(request, pk):
    book_request = get_object_or_404(BookRequest, pk=pk)
    try:
        cancel_request(request_obj=book_request, student=request.user)
    except ValidationError as exc:
        messages.error(request, _error_message(exc))
    else:
        messages.success(request, "Request cancelled.")
    return redirect("student_requests")


@student_required
def student_my_books(request):
    issues = BookIssue.objects.filter(student=request.user).select_related("book", "book__category", "fine")
    active = list(issues.filter(status=BookIssue.Status.ISSUED).order_by("due_date"))
    unpaid = Fine.objects.filter(student=request.user, is_paid=False).aggregate(total=Sum("amount"))["total"] or 0
    return render(request, "my_books.html", {
        "active_issues": active,
        "overdue": [issue for issue in active if issue.is_overdue],
        "due_soon": [issue for issue in active if issue.is_due_soon and not issue.is_overdue],
        "reservations": Reservation.objects.filter(student=request.user)
        .select_related("book").order_by("-created_at"),
        "unpaid_total": unpaid, "active_count": len(active),
    })


@student_required
def student_history(request):
    history = BookIssue.objects.filter(student=request.user).select_related(
        "book", "book__category", "fine"
    ).order_by("-issue_date", "-id")
    fines = Fine.objects.filter(student=request.user).select_related("issue", "issue__book")
    return render(request, "history.html", {
        "page_obj": Paginator(history, PAGE_SIZE).get_page(request.GET.get("page")),
        "fines": fines[:10],
        "fines_total": fines.aggregate(total=Sum("amount"))["total"] or 0,
        "unpaid_total": fines.filter(is_paid=False).aggregate(total=Sum("amount"))["total"] or 0,
    })


@student_required
def student_fine_pay(request, pk):
    """Demo online fine payment. No gateway is used and no card is stored."""
    fine = get_object_or_404(
        Fine.objects.select_related("issue", "issue__book"), pk=pk, student=request.user
    )
    form = DemoCardForm()
    if request.method == "POST" and not fine.is_paid:
        form = DemoCardForm(request.POST)
        if form.is_valid():
            try:
                pay_fine_online(fine=fine, student=request.user)
            except ValidationError as exc:
                messages.error(request, _error_message(exc))
            else:
                messages.success(
                    request,
                    f"Demo payment of ₹{fine.amount} received. Reference {fine.payment_reference}.",
                )
                return redirect("student_fine_pay", pk=fine.pk)
    return render(request, "pay_fine.html", {"fine": fine, "form": form})


@student_required
@require_POST
def student_reserve_book(request, pk):
    book = get_object_or_404(Book, pk=pk, is_active=True)
    try:
        reserve_book(student=request.user, book=book)
    except ValidationError as exc:
        messages.error(request, _error_message(exc))
    else:
        messages.success(
            request,
            f"You joined the waiting list for “{book.title}”. We will notify you when a copy is free.",
        )
    return redirect("book_detail", pk=book.pk)


@student_required
@require_POST
def student_cancel_reservation(request, pk):
    reservation = get_object_or_404(Reservation, pk=pk, student=request.user)
    try:
        cancel_reservation(reservation=reservation, student=request.user)
    except ValidationError as exc:
        messages.error(request, _error_message(exc))
    else:
        messages.success(request, "Reservation cancelled.")
    return redirect("student_my_books")
