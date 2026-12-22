"""Administrator dashboard, student management, reports and settings."""
from datetime import date, timedelta
from decimal import Decimal

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, DecimalField, OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce, TruncMonth
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.forms import AdminStudentEditForm
from accounts.models import DEPARTMENT_CHOICES, YEAR_CHOICES, StudentProfile, User
from accounts.permissions import admin_required, student_required
from books.models import Book, Category
from circulation.forms import ManualFineForm
from circulation.models import BookIssue, BookRequest, Fine, Reservation
from circulation.services import add_manual_fine, change_due_date, refresh_overdues
from notifications.models import ActivityLog, Notification

from .forms import LibrarySettingsForm
from .models import LibrarySettings

PAGE_SIZE = 10
ZERO = Decimal("0.00")


def _get_student(pk):
    """Fetch a student profile, refusing staff accounts and missing profiles."""
    profile = get_object_or_404(StudentProfile.objects.select_related("user"), user_id=pk)
    if profile.user.is_staff or profile.user.role != User.Roles.STUDENT:
        raise Http404("Student not found")
    return profile


@admin_required
def admin_dashboard(request):
    refresh_overdues()
    today = timezone.localdate()
    copies = Book.objects.aggregate(total=Sum("total_quantity"), available=Sum("available_quantity"))
    fines = Fine.objects.aggregate(
        unpaid=Sum("amount", filter=Q(is_paid=False)), paid=Sum("amount", filter=Q(is_paid=True))
    )
    stats = [
        {"label": "Total books", "value": Book.objects.filter(is_active=True).count(),
         "hint": f"{copies['total'] or 0} copies in the catalogue", "icon": "book", "tone": "primary"},
        {"label": "Available copies", "value": copies["available"] or 0,
         "hint": "Ready to be issued", "icon": "check", "tone": "success"},
        {"label": "Books on loan", "value": BookIssue.objects.filter(status=BookIssue.Status.ISSUED).count(),
         "hint": "Currently with students", "icon": "loan", "tone": "primary"},
        {"label": "Registered students", "value": StudentProfile.objects.filter(user__is_active=True).count(),
         "hint": f"{StudentProfile.objects.filter(user__is_active=False).count()} deactivated",
         "icon": "users", "tone": "neutral"},
        {"label": "Pending requests",
         "value": BookRequest.objects.filter(status=BookRequest.Status.PENDING).count(),
         "hint": "Awaiting review", "icon": "inbox", "tone": "warning"},
        {"label": "Overdue books",
         "value": BookIssue.objects.filter(status=BookIssue.Status.ISSUED, due_date__lt=today).count(),
         "hint": "Past their due date", "icon": "clock", "tone": "danger"},
        {"label": "Categories", "value": Category.objects.count(),
         "hint": "Catalogue sections", "icon": "tag", "tone": "neutral"},
        {"label": "Outstanding fines", "value": f"₹{fines['unpaid'] or 0:.2f}",
         "hint": f"₹{fines['paid'] or 0:.2f} collected so far", "icon": "cash", "tone": "danger"},
    ]
    issues = BookIssue.objects.select_related("book", "student")
    return render(request, "admin_dashboard.html", {
        "stats": stats,
        "recent_students": StudentProfile.objects.select_related("user").order_by("-created_at")[:5],
        "recent_issues": issues.filter(status=BookIssue.Status.ISSUED).order_by("-issue_date", "-id")[:5],
        "recent_returns": issues.filter(status=BookIssue.Status.RETURNED).order_by("-return_date", "-id")[:5],
        "pending_requests": BookRequest.objects.select_related("book", "student")
        .filter(status=BookRequest.Status.PENDING).order_by("created_at")[:5],
        "overdue_loans": issues.filter(status=BookIssue.Status.ISSUED, due_date__lt=today)
        .order_by("due_date")[:5],
        "activities": ActivityLog.objects.select_related("actor")[:6],
        "today": today,
    })


@admin_required
def student_list(request):
    unpaid = (
        Fine.objects.filter(student=OuterRef("user"), is_paid=False)
        .values("student").annotate(total=Sum("amount")).values("total")[:1]
    )
    students = StudentProfile.objects.select_related("user").annotate(
        loan_count=Count("user__issues", filter=Q(user__issues__status=BookIssue.Status.ISSUED), distinct=True),
        fine_total=Coalesce(
            Subquery(unpaid, output_field=DecimalField(max_digits=9, decimal_places=2)), Value(ZERO)
        ),
    )
    query = request.GET.get("q", "").strip()
    department = request.GET.get("department", "").strip()
    year = request.GET.get("year", "").strip()
    status = request.GET.get("status", "").strip()
    sort = request.GET.get("sort", "newest")
    if query:
        students = students.filter(
            Q(user__username__icontains=query) | Q(user__first_name__icontains=query)
            | Q(user__last_name__icontains=query) | Q(user__email__icontains=query)
            | Q(enrollment_number__icontains=query) | Q(student_id__icontains=query)
            | Q(roll_number__icontains=query) | Q(prn__icontains=query)
        )
    if department:
        students = students.filter(department=department)
    if year.isdigit():
        students = students.filter(year_of_study=int(year))
    if status == "active":
        students = students.filter(user__is_active=True)
    elif status == "inactive":
        students = students.filter(user__is_active=False)
    ordering = {
        "newest": "-created_at", "oldest": "created_at", "name": "user__first_name",
        "loans": "-loan_count", "fines": "-fine_total",
    }
    students = students.order_by(ordering.get(sort, "-created_at"))
    return render(request, "students.html", {
        "page_obj": Paginator(students, PAGE_SIZE).get_page(request.GET.get("page")),
        "total_students": StudentProfile.objects.count(), "query": query,
        "department": department, "year": year, "status": status, "sort": sort,
        "departments": DEPARTMENT_CHOICES, "years": YEAR_CHOICES,
    })


@admin_required
def student_detail(request, pk):
    profile = _get_student(pk)
    student = profile.user
    issues = BookIssue.objects.filter(student=student).select_related(
        "book", "book__category", "fine", "issued_by", "returned_to"
    ).order_by("-issue_date", "-id")
    all_issues = list(issues)
    current_loans = [i for i in all_issues if i.is_active]
    returned_loans = [i for i in all_issues if not i.is_active]
    requests_qs = BookRequest.objects.filter(student=student).select_related(
        "book", "decided_by"
    ).order_by("-created_at")
    fines_qs = Fine.objects.filter(student=student).select_related("issue", "issue__book", "recorded_by")
    stats = {
        "total_borrowed": len(all_issues),
        "current": len(current_loans),
        "returned": len(returned_loans),
        "pending": requests_qs.filter(status=BookRequest.Status.PENDING).count(),
        "rejected": requests_qs.filter(status=BookRequest.Status.REJECTED).count(),
        "overdue": sum(1 for i in current_loans if i.is_overdue),
        "late_returns": sum(1 for i in returned_loans if i.is_overdue),
        "unpaid_fines": fines_qs.filter(is_paid=False).aggregate(total=Sum("amount"))["total"] or ZERO,
        "lifetime_fines": fines_qs.aggregate(total=Sum("amount"))["total"] or ZERO,
    }
    return render(request, "student_detail.html", {
        "profile": profile, "student": student, "stats": stats,
        "current_loans": current_loans,
        "overdue_loans": [i for i in current_loans if i.is_overdue],
        "returned_loans": returned_loans, "history": all_issues,
        "requests": requests_qs[:10], "fines": fines_qs[:10],
        "reservations": Reservation.objects.filter(student=student).select_related("book")
        .order_by("-created_at")[:5],
        "today": timezone.localdate(), "fine_form": ManualFineForm(),
    })


@admin_required
@require_POST
def student_change_due_date(request, pk, issue_pk):
    """Set a new due date for one of this student's active loans."""
    profile = _get_student(pk)
    issue = get_object_or_404(BookIssue, pk=issue_pk, student=profile.user)
    if request.POST.get("extend"):
        new_due = timezone.localdate() + timedelta(days=LibrarySettings.load().loan_duration_days)
    else:
        try:
            new_due = date.fromisoformat(request.POST.get("due_date", "").strip())
        except ValueError:
            messages.error(request, "Choose a valid due date.")
            return redirect("admin_student_detail", pk=profile.user_id)
    try:
        change_due_date(issue=issue, new_due_date=new_due, staff=request.user)
    except ValidationError as exc:
        messages.error(request, exc.messages[0] if exc.messages else str(exc))
    else:
        messages.success(request, f"Due date for “{issue.book.title}” is now {new_due:%d %b %Y}.")
    return redirect("admin_student_detail", pk=profile.user_id)


@admin_required
@require_POST
def student_add_fine(request, pk):
    """Add a manual fine, such as a charge for a damaged book."""
    profile = _get_student(pk)
    form = ManualFineForm(request.POST)
    if not form.is_valid():
        messages.error(request, next(iter(form.errors.values()))[0])
        return redirect("admin_student_detail", pk=profile.user_id)
    try:
        fine = add_manual_fine(
            student=profile.user, amount=form.cleaned_data["amount"],
            reason=form.cleaned_data["reason"], staff=request.user,
        )
    except ValidationError as exc:
        messages.error(request, exc.messages[0] if exc.messages else str(exc))
    else:
        messages.success(request, f"Added a fine of ₹{fine.amount} to {profile.user.full_name}.")
    return redirect("admin_student_detail", pk=profile.user_id)


@admin_required
def student_edit(request, pk):
    profile = _get_student(pk)
    form = AdminStudentEditForm(student=profile.user)
    if request.method == "POST":
        form = AdminStudentEditForm(request.POST, student=profile.user)
        if form.is_valid():
            form.save()
            ActivityLog.record(
                request.user, "Student updated",
                f"Updated details for {profile.user.full_name} ({profile.student_id}).",
                profile.student_id,
            )
            messages.success(request, "Student details updated.")
            return redirect("admin_student_detail", pk=profile.user_id)
    return render(request, "student_edit.html", {
        "profile": profile, "student": profile.user, "form": form,
    })


@admin_required
def student_toggle_active(request, pk):
    profile = _get_student(pk)
    student = profile.user
    if request.method == "POST":
        if student.pk == request.user.pk:
            messages.error(request, "You cannot deactivate your own account.")
            return redirect("admin_student_detail", pk=student.pk)
        if student.is_active and BookIssue.objects.filter(
            student=student, status=BookIssue.Status.ISSUED
        ).exists():
            messages.error(
                request,
                "This student still has books on loan. Record the returns before "
                "deactivating the account.",
            )
            return redirect("admin_student_detail", pk=student.pk)
        student.is_active = not student.is_active
        student.save(update_fields=["is_active", "updated_at"])
        state = "activated" if student.is_active else "deactivated"
        ActivityLog.record(
            request.user, f"Student {state}",
            f"{state.title()} {student.full_name}'s account ({profile.student_id}).",
            profile.student_id,
        )
        messages.success(request, f"{student.full_name}'s account was {state}.")
        return redirect("admin_student_detail", pk=student.pk)
    return render(request, "confirm.html", {
        "title": "Deactivate student account" if student.is_active else "Reactivate student account",
        "message": (
            f"{student.full_name} will no longer be able to sign in or borrow books. "
            f"Borrowing history and fines are kept."
            if student.is_active else f"{student.full_name} will regain access to the student panel."
        ),
        "confirm_label": "Deactivate account" if student.is_active else "Reactivate account",
        "cancel_url": "admin_student_detail", "cancel_pk": student.pk, "danger": student.is_active,
    })


@admin_required
def reports(request):
    refresh_overdues()
    today = timezone.localdate()
    totals = {
        "books": Book.objects.filter(is_active=True).count(),
        "copies": Book.objects.aggregate(total=Sum("total_quantity"))["total"] or 0,
        "students": StudentProfile.objects.count(),
        "loans": BookIssue.objects.count(),
        "active_loans": BookIssue.objects.filter(status=BookIssue.Status.ISSUED).count(),
        "overdue": BookIssue.objects.filter(status=BookIssue.Status.ISSUED, due_date__lt=today).count(),
        "fines_unpaid": Fine.objects.filter(is_paid=False).aggregate(total=Sum("amount"))["total"] or ZERO,
        "fines_paid": Fine.objects.filter(is_paid=True).aggregate(total=Sum("amount"))["total"] or ZERO,
    }
    most_borrowed = list(
        Book.objects.annotate(times=Count("issues")).filter(times__gt=0).order_by("-times", "title")[:8]
    )
    peak = max((book.times for book in most_borrowed), default=0) or 1
    for book in most_borrowed:
        book.percent = round(book.times / peak * 100)
    active_students = list(
        StudentProfile.objects.select_related("user").annotate(times=Count("user__issues"))
        .filter(times__gt=0).order_by("-times", "student_id")[:8]
    )
    peak = max((row.times for row in active_students), default=0) or 1
    for row in active_students:
        row.percent = round(row.times / peak * 100)

    cursor = today.replace(day=1)
    months = []
    for _ in range(6):
        months.append(cursor)
        cursor = (cursor - timedelta(days=1)).replace(day=1)
    months.reverse()
    issue_map = {
        row["month"]: row["count"]
        for row in BookIssue.objects.filter(issue_date__gte=months[0])
        .annotate(month=TruncMonth("issue_date")).values("month").annotate(count=Count("id"))
    }
    return_map = {
        row["month"]: row["count"]
        for row in BookIssue.objects.filter(return_date__gte=months[0])
        .annotate(month=TruncMonth("return_date")).values("month").annotate(count=Count("id"))
    }
    monthly = [{
        "label": month.strftime("%b %Y"),
        "issues": issue_map.get(month, 0),
        "returns": return_map.get(month, 0),
    } for month in months]
    month_peak = max([max(row["issues"], row["returns"]) for row in monthly] + [1])
    for row in monthly:
        row["issue_pct"] = round(row["issues"] / month_peak * 100)
        row["return_pct"] = round(row["returns"] / month_peak * 100)

    return render(request, "reports.html", {
        "totals": totals,
        "most_borrowed": most_borrowed,
        "active_students": active_students,
        "monthly": monthly,
        "overdue_loans": BookIssue.objects.select_related("book", "student")
        .filter(status=BookIssue.Status.ISSUED, due_date__lt=today).order_by("due_date")[:10],
        "fine_students": list(
            Fine.objects.filter(is_paid=False)
            .values("student__first_name", "student__last_name", "student__username")
            .annotate(total=Sum("amount"), count=Count("id")).order_by("-total")[:6]
        ),
        "borrowing_report": StudentProfile.objects.select_related("user").annotate(
            total_loans=Count("user__issues", distinct=True),
            active_total=Count(
                "user__issues", filter=Q(user__issues__status=BookIssue.Status.ISSUED), distinct=True
            ),
        ).order_by("-total_loans", "student_id")[:10],
    })


@admin_required
def admin_settings(request):
    settings_obj = LibrarySettings.load()
    form = LibrarySettingsForm(instance=settings_obj)
    if request.method == "POST":
        form = LibrarySettingsForm(request.POST, instance=settings_obj)
        if form.is_valid():
            form.save()
            ActivityLog.record(
                request.user, "Settings updated",
                "Library policies and borrowing rules were updated.", "Library settings",
            )
            messages.success(request, "Library settings saved.")
            return redirect("admin_settings")
    return render(request, "settings.html", {"form": form, "settings_obj": settings_obj})


@admin_required
def activity_log(request):
    entries = ActivityLog.objects.select_related("actor")
    query = request.GET.get("q", "").strip()
    if query:
        entries = entries.filter(
            Q(action__icontains=query) | Q(description__icontains=query)
            | Q(actor__username__icontains=query)
        )
    return render(request, "activity.html", {
        "page_obj": Paginator(entries, 20).get_page(request.GET.get("page")), "query": query,
    })


@student_required
def virtual_id_card(request):
    profile = get_object_or_404(StudentProfile.objects.select_related("user"), user=request.user)
    return render(request, "id_card.html", {"profile": profile})


@student_required
def student_dashboard(request):
    refresh_overdues()
    student = request.user
    enrollment_popup = request.session.pop("enrollment_popup", None)
    issues = BookIssue.objects.filter(student=student).select_related("book", "fine")
    active = list(issues.filter(status=BookIssue.Status.ISSUED).order_by("due_date"))
    overdue = [issue for issue in active if issue.is_overdue]
    due_soon = [issue for issue in active if issue.is_due_soon and not issue.is_overdue]
    unpaid = Fine.objects.filter(student=student, is_paid=False).aggregate(total=Sum("amount"))["total"] or ZERO
    requests_qs = BookRequest.objects.filter(student=student)
    reservations = Reservation.objects.filter(
        student=student, status__in=[Reservation.Status.WAITING, Reservation.Status.READY]
    ).select_related("book").order_by("created_at")
    borrowed_ids = list(issues.values_list("book_id", flat=True))
    category_ids = list(Book.objects.filter(pk__in=borrowed_ids).values_list("category_id", flat=True))
    recommended = list(
        Book.objects.filter(is_active=True, available_quantity__gt=0, category_id__in=category_ids)
        .exclude(pk__in=borrowed_ids).select_related("category").order_by("-created_at")[:4]
    )
    if not recommended:
        recommended = list(
            Book.objects.filter(is_active=True, available_quantity__gt=0)
            .select_related("category").order_by("-created_at")[:4]
        )
    stats = [
        {"label": "Books borrowed", "value": issues.count(),
         "hint": f"{issues.filter(status=BookIssue.Status.RETURNED).count()} returned so far",
         "icon": "book", "tone": "primary"},
        {"label": "Currently issued", "value": len(active),
         "hint": f"Limit {LibrarySettings.load().max_books_per_student} books",
         "icon": "loan", "tone": "primary"},
        {"label": "Pending requests",
         "value": requests_qs.filter(status=BookRequest.Status.PENDING).count(),
         "hint": "Awaiting librarian review", "icon": "inbox", "tone": "warning"},
        {"label": "Overdue books", "value": len(overdue), "hint": "Return as soon as possible",
         "icon": "clock", "tone": "danger" if overdue else "success"},
        {"label": "Outstanding fines", "value": f"₹{unpaid:.2f}", "hint": "Pay online or at the desk",
         "icon": "cash", "tone": "danger" if unpaid else "success"},
    ]
    return render(request, "dashboard.html", {
        "stats": stats, "enrollment_popup": enrollment_popup,
        "active_issues": active[:4], "due_soon": due_soon, "overdue": overdue,
        "pending_requests": requests_qs.filter(status=BookRequest.Status.PENDING)
        .select_related("book")[:4],
        "recommended": recommended,
        "recent_books": list(
            Book.objects.filter(is_active=True).select_related("category").order_by("-created_at")[:4]
        ),
        "popular_books": list(
            Book.objects.filter(is_active=True).select_related("category").annotate(loan_total=Count("issues"))
            .filter(loan_total__gt=0).order_by("-loan_total", "title")[:4]
        ),
        "reservations": reservations[:4],
        "unpaid_fines": Fine.objects.filter(student=student, is_paid=False)
        .select_related("issue", "issue__book").order_by("-created_at")[:5],
        "notifications": Notification.objects.filter(user=student)[:4],
    })
