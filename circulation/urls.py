from django.urls import path

from . import views

urlpatterns = [
    # Staff circulation desk
    path("admin-panel/requests/", views.admin_requests, name="admin_requests"),
    path(
        "admin-panel/requests/<int:pk>/approve/",
        views.admin_approve_request,
        name="admin_request_approve",
    ),
    path(
        "admin-panel/requests/<int:pk>/reject/",
        views.admin_reject_request,
        name="admin_request_reject",
    ),
    path("admin-panel/issues/", views.admin_issues, name="admin_issues"),
    path(
        "admin-panel/issues/new/",
        views.admin_issue_create,
        name="admin_issue_create",
    ),
    path("admin-panel/returns/", views.admin_returns, name="admin_returns"),
    path(
        "admin-panel/returns/<int:pk>/accept/",
        views.admin_return_book,
        name="admin_return_book",
    ),
    path(
        "admin-panel/returns/history/",
        views.admin_return_history,
        name="admin_return_history",
    ),
    path("admin-panel/fines/", views.admin_fines, name="admin_fines"),
    path(
        "admin-panel/fines/<int:pk>/pay/",
        views.admin_fine_pay,
        name="admin_fine_pay",
    ),
    # Student borrowing
    path("student/requests/", views.student_requests, name="student_requests"),
    path(
        "student/requests/book/<int:pk>/",
        views.student_request_book,
        name="student_request_book",
    ),
    path(
        "student/requests/<int:pk>/cancel/",
        views.student_cancel_request,
        name="student_cancel_request",
    ),
    path("student/my-books/", views.student_my_books, name="student_my_books"),
    path("student/history/", views.student_history, name="student_history"),
    path(
        "student/fines/<int:pk>/pay/",
        views.student_fine_pay,
        name="student_fine_pay",
    ),
    path(
        "student/reservations/<int:pk>/new/",
        views.student_reserve_book,
        name="student_reserve_book",
    ),
    path(
        "student/reservations/<int:pk>/cancel/",
        views.student_cancel_reservation,
        name="student_cancel_reservation",
    ),
]
