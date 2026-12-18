from django.contrib import admin

from .models import BookIssue, BookRequest, Fine, Reservation


@admin.register(BookRequest)
class BookRequestAdmin(admin.ModelAdmin):
    list_display = ("student", "book", "status", "created_at", "decided_by")
    list_filter = ("status",)
    search_fields = ("student__username", "book__title")
    raw_id_fields = ("student", "book", "decided_by")


@admin.register(BookIssue)
class BookIssueAdmin(admin.ModelAdmin):
    list_display = (
        "book",
        "student",
        "issue_date",
        "due_date",
        "return_date",
        "status",
    )
    list_filter = ("status",)
    search_fields = ("student__username", "book__title", "book__isbn")
    raw_id_fields = ("student", "book", "request", "issued_by", "returned_to")


@admin.register(Fine)
class FineAdmin(admin.ModelAdmin):
    list_display = ("student", "amount", "days_overdue", "is_paid", "created_at")
    list_filter = ("is_paid",)
    search_fields = ("student__username", "issue__book__title")
    raw_id_fields = ("issue", "student", "recorded_by")


@admin.register(Reservation)
class ReservationAdmin(admin.ModelAdmin):
    list_display = ("book", "student", "status", "created_at")
    list_filter = ("status",)
    search_fields = ("student__username", "book__title")
    raw_id_fields = ("book", "student")
