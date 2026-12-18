from django.contrib import admin

from .models import ActivityLog, Notification


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ("title", "user", "category", "is_read", "created_at")
    list_filter = ("category", "is_read")
    search_fields = ("title", "message", "user__username")
    raw_id_fields = ("user",)


@admin.register(ActivityLog)
class ActivityLogAdmin(admin.ModelAdmin):
    list_display = ("action", "actor", "target", "created_at")
    list_filter = ("action",)
    search_fields = ("description", "target", "actor__username")
    raw_id_fields = ("actor",)
    readonly_fields = ("actor", "action", "description", "target", "created_at")
