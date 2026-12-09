from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import StudentProfile, User


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    list_display = ("username", "full_name", "email", "role", "is_active", "is_staff")
    list_filter = ("role", "is_staff", "is_active")
    search_fields = ("username", "first_name", "last_name", "email")
    fieldsets = UserAdmin.fieldsets + (
        (
            "Library profile",
            {"fields": ("role", "phone", "address", "theme_preference")},
        ),
    )
    add_fieldsets = UserAdmin.add_fieldsets + (
        ("Library profile", {"fields": ("role", "email", "first_name", "last_name")}),
    )


@admin.register(StudentProfile)
class StudentProfileAdmin(admin.ModelAdmin):
    list_display = (
        "student_id",
        "user",
        "enrollment_number",
        "department",
        "year_of_study",
        "created_at",
    )
    list_filter = ("department", "year_of_study")
    search_fields = (
        "student_id",
        "enrollment_number",
        "user__username",
        "user__first_name",
        "user__last_name",
    )
    readonly_fields = ("student_id", "created_at", "updated_at")
