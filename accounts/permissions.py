"""Server-side role checks.

Hiding a navigation link is never enough: every restricted view is guarded by
one of the helpers below.
"""

from functools import wraps

from django.conf import settings
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied


def is_admin(user):
    return bool(getattr(user, "is_authenticated", False) and user.is_admin_user)


def is_student(user):
    return bool(getattr(user, "is_authenticated", False) and user.is_student_user)


class AdminRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Allow only authenticated, active staff accounts."""

    def test_func(self):
        return is_admin(self.request.user)


class StudentRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Allow only authenticated, active student accounts."""

    def test_func(self):
        return is_student(self.request.user)


def _guard(check, view_func):
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path(), settings.LOGIN_URL)
        if not check(request.user):
            raise PermissionDenied
        return view_func(request, *args, **kwargs)

    return wrapper


def admin_required(view_func):
    return _guard(is_admin, view_func)


def student_required(view_func):
    return _guard(is_student, view_func)
