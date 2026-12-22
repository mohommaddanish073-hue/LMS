from django.contrib import admin

from .models import BookIssue, BookRequest, Fine, Reservation


@admin.register(BookRequest)
class BookRequestAdmin(admin.ModelAdmin):
    list_display = ("student", "book", "status", "created_at")
    list_filter = ("status",)
    search_fields = ("student__username", "book__title")


@admin.register(BookIssue)
class BookIssueAdmin(admin.ModelAdmin):
    list_display = ("book", "student", "issue_date", "due_date", "status")
    list_filter = ("status",)
    search_fields = ("book__title", "student__username")


@admin.register(Fine)
class FineAdmin(admin.ModelAdmin):
    list_display = ("student", "amount", "is_paid", "created_at")
    list_filter = ("is_paid",)
    search_fields = ("student__username",)


@admin.register(Reservation)
class ReservationAdmin(admin.ModelAdmin):
    list_display = ("book", "student", "status", "created_at")
    list_filter = ("status",)
