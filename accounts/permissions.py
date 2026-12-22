"""Server-side role checks used by every protected view."""
from functools import wraps

from django.conf import settings
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied


def is_admin(user):
    return bool(getattr(user, "is_authenticated", False) and user.is_admin_user)


def is_student(user):
    return bool(getattr(user, "is_authenticated", False) and user.is_student_user)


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
