"""Authentication, theme preference and personal profile."""

from django.contrib import messages
from django.contrib.auth import logout as auth_logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import (
    LoginView,
    PasswordChangeView,
    PasswordResetCompleteView,
    PasswordResetConfirmView,
    PasswordResetDoneView,
    PasswordResetView,
)
from django.db.models import Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST
from django.views.generic import FormView

from circulation.models import BookIssue, BookRequest, Fine
from notifications.models import ActivityLog

from .forms import (
    AdminLoginForm,
    ProfileForm,
    StyledPasswordChangeForm,
    StyledPasswordResetForm,
    StyledSetPasswordForm,
    StudentLoginForm,
    StudentRegistrationForm,
)
from .models import StudentProfile
from .permissions import is_admin, student_required

THEMES = ("light", "dark")


def _sync_theme(request, user):
    preference = user.theme_preference if user.theme_preference in THEMES else "light"
    request.session["theme"] = preference


class RegisterView(FormView):
    template_name = "accounts/register.html"
    form_class = StudentRegistrationForm
    success_url = reverse_lazy("login")

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect("home")
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        form.save()
        messages.success(
            self.request,
            "Your student account has been created. Your enrollment number is "
            f"{form.profile.enrollment_number} — sign in to start borrowing.",
        )
        return redirect("login")


class StudentLoginView(LoginView):
    template_name = "accounts/login.html"
    authentication_form = StudentLoginForm
    redirect_authenticated_user = True

    def form_valid(self, form):
        response = super().form_valid(form)
        _sync_theme(self.request, self.request.user)
        messages.success(
            self.request, f"Welcome back, {self.request.user.full_name}."
        )
        profile = getattr(self.request.user, "student_profile", None)
        if profile is not None:
            # Shown once, in a CSS-only popup on the dashboard after signing in.
            self.request.session["enrollment_popup"] = {
                "enrollment_number": profile.enrollment_number,
                "student_id": profile.student_id,
            }
        ActivityLog.record(self.request.user, "Signed in", "Student signed in.")
        return response

    def get_success_url(self):
        if is_admin(self.request.user):
            return reverse("admin_dashboard")
        return reverse("student_dashboard")


class AdminLoginView(LoginView):
    template_name = "accounts/admin_login.html"
    authentication_form = AdminLoginForm
    redirect_authenticated_user = True

    def form_valid(self, form):
        response = super().form_valid(form)
        _sync_theme(self.request, self.request.user)
        messages.success(
            self.request,
            f"Administrator session started for {self.request.user.full_name}.",
        )
        ActivityLog.record(self.request.user, "Signed in", "Administrator signed in.")
        return response

    def get_success_url(self):
        return reverse("admin_dashboard")


@require_POST
def logout_view(request):
    """Sign out (POST only so a link cannot end the session)."""
    if request.user.is_authenticated:
        ActivityLog.record(request.user, "Signed out", "User signed out.")
    auth_logout(request)
    messages.info(request, "You have been signed out.")
    return redirect("login")


@require_POST
def set_theme(request):
    """Persist the chosen theme in the session and on the user account."""
    choice = request.POST.get("theme")
    if choice not in THEMES:
        messages.error(request, "Unsupported theme option.")
        return redirect("home")

    request.session["theme"] = choice
    if request.user.is_authenticated:
        request.user.theme_preference = choice
        request.user.save(update_fields=["theme_preference", "updated_at"])

    next_url = request.POST.get("next") or "/"
    if not url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        next_url = "/"
    return redirect(next_url)


@student_required
def profile(request):
    profile_obj = get_object_or_404(
        StudentProfile.objects.select_related("user"), user=request.user
    )
    form = ProfileForm(instance=request.user)

    if request.method == "POST":
        form = ProfileForm(request.POST, instance=request.user)
        if form.is_valid():
            form.save()
            ActivityLog.record(
                request.user, "Profile updated", "Student updated profile details."
            )
            messages.success(request, "Your profile has been updated.")
            return redirect("profile")

    issues = BookIssue.objects.filter(student=request.user)
    fines = Fine.objects.filter(student=request.user)
    stats = {
        "total_borrowed": issues.count(),
        "active": issues.filter(status=BookIssue.Status.ISSUED).count(),
        "returned": issues.filter(status=BookIssue.Status.RETURNED).count(),
        "pending_requests": BookRequest.objects.filter(
            student=request.user, status=BookRequest.Status.PENDING
        ).count(),
        "unpaid_fines": fines.filter(is_paid=False).aggregate(total=Sum("amount"))[
            "total"
        ]
        or 0,
    }
    return render(
        request,
        "accounts/profile.html",
        {"profile": profile_obj, "form": form, "stats": stats},
    )


class PasswordChange(PasswordChangeView):
    template_name = "accounts/password_change.html"
    form_class = StyledPasswordChangeForm
    success_url = reverse_lazy("password_change_done")


@login_required
def password_change_done(request):
    messages.success(request, "Your password has been updated successfully.")
    return render(request, "accounts/password_change_done.html")


class PasswordReset(PasswordResetView):
    template_name = "accounts/password_reset.html"
    email_template_name = "accounts/password_reset_email.txt"
    subject_template_name = "accounts/password_reset_subject.txt"
    form_class = StyledPasswordResetForm
    success_url = reverse_lazy("password_reset_done")


class PasswordResetDone(PasswordResetDoneView):
    template_name = "accounts/password_reset_done.html"


class PasswordResetConfirm(PasswordResetConfirmView):
    template_name = "accounts/password_reset_confirm.html"
    form_class = StyledSetPasswordForm
    success_url = reverse_lazy("password_reset_complete")


class PasswordResetComplete(PasswordResetCompleteView):
    template_name = "accounts/password_reset_complete.html"
