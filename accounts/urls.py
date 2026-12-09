from django.urls import path

from . import views

urlpatterns = [
    path("login/", views.StudentLoginView.as_view(), name="login"),
    path("admin-login/", views.AdminLoginView.as_view(), name="admin_login"),
    path("logout/", views.logout_view, name="logout"),
    path("register/", views.RegisterView.as_view(), name="register"),
    path("theme/", views.set_theme, name="set_theme"),
    path("profile/", views.profile, name="profile"),
    path(
        "password/change/",
        views.PasswordChange.as_view(),
        name="password_change",
    ),
    path(
        "password/change/done/",
        views.password_change_done,
        name="password_change_done",
    ),
    path("password/reset/", views.PasswordReset.as_view(), name="password_reset"),
    path(
        "password/reset/sent/",
        views.PasswordResetDone.as_view(),
        name="password_reset_done",
    ),
    path(
        "password/reset/<uidb64>/<token>/",
        views.PasswordResetConfirm.as_view(),
        name="password_reset_confirm",
    ),
    path(
        "password/reset/complete/",
        views.PasswordResetComplete.as_view(),
        name="password_reset_complete",
    ),
]
