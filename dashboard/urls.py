from django.urls import path

from . import views

urlpatterns = [
    # Administrator panel
    path("admin-panel/dashboard/", views.admin_dashboard, name="admin_dashboard"),
    path("admin-panel/students/", views.student_list, name="admin_students"),
    path(
        "admin-panel/students/<int:pk>/",
        views.student_detail,
        name="admin_student_detail",
    ),
    path(
        "admin-panel/students/<int:pk>/edit/",
        views.student_edit,
        name="admin_student_edit",
    ),
    path(
        "admin-panel/students/<int:pk>/status/",
        views.student_toggle_active,
        name="admin_student_toggle",
    ),
    path(
        "admin-panel/students/<int:pk>/loans/<int:issue_pk>/due/",
        views.student_change_due_date,
        name="admin_student_due",
    ),
    path(
        "admin-panel/students/<int:pk>/fines/add/",
        views.student_add_fine,
        name="admin_student_fine",
    ),
    path("admin-panel/reports/", views.reports, name="admin_reports"),
    path("admin-panel/settings/", views.admin_settings, name="admin_settings"),
    path("admin-panel/activity/", views.activity_log, name="admin_activity"),
    # Student panel
    path("student/dashboard/", views.student_dashboard, name="student_dashboard"),
    path("student/id-card/", views.virtual_id_card, name="virtual_id_card"),
]
