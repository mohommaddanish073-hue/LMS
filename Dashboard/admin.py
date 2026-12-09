from django.contrib import admin

from .models import LibrarySettings


@admin.register(LibrarySettings)
class LibrarySettingsAdmin(admin.ModelAdmin):
    list_display = ("library_name", "max_books_per_student", "loan_duration_days", "fine_per_day")

    def has_add_permission(self, request):
        return not LibrarySettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False
