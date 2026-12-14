from django.urls import path

from . import views

urlpatterns = [
    # Student catalogue
    path("library/", views.student_library, name="student_library"),
    path("library/<int:pk>/", views.book_detail, name="book_detail"),
    # Admin books
    path("admin-panel/books/", views.admin_books, name="admin_books"),
    path("admin-panel/books/add/", views.book_create, name="admin_book_create"),
    path(
        "admin-panel/books/<int:pk>/edit/",
        views.book_update,
        name="admin_book_edit",
    ),
    path(
        "admin-panel/books/<int:pk>/delete/",
        views.book_delete,
        name="admin_book_delete",
    ),
    path(
        "admin-panel/books/<int:pk>/archive/",
        views.book_archive,
        name="admin_book_archive",
    ),
    path(
        "admin-panel/books/<int:pk>/stock/",
        views.book_adjust_stock,
        name="admin_book_stock",
    ),
    # Admin categories
    path("admin-panel/categories/", views.admin_categories, name="admin_categories"),
    path(
        "admin-panel/categories/add/",
        views.category_create,
        name="admin_category_create",
    ),
    path(
        "admin-panel/categories/<int:pk>/edit/",
        views.category_update,
        name="admin_category_edit",
    ),
    path(
        "admin-panel/categories/<int:pk>/delete/",
        views.category_delete,
        name="admin_category_delete",
    ),
]
