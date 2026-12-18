from django.contrib import admin

from .models import Book, Category


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "created_at")
    search_fields = ("name",)
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Book)
class BookAdmin(admin.ModelAdmin):
    list_display = (
        "title",
        "author",
        "isbn",
        "category",
        "available_quantity",
        "total_quantity",
        "is_active",
    )
    list_filter = ("category", "is_active")
    search_fields = ("title", "author", "isbn", "shelf_number")
    raw_id_fields = ("added_by",)
