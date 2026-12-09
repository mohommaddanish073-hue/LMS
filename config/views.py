from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache

from accounts.permissions import is_admin


@never_cache
def home(request):
    """Send each visitor to the panel that matches their role."""
    if not request.user.is_authenticated:
        return redirect("login")
    if is_admin(request.user):
        return redirect("admin_dashboard")
    return redirect("student_dashboard")


def error_403(request, exception=None):
    return render(request, "errors/403.html", status=403)


def error_404(request, exception=None):
    return render(request, "errors/404.html", status=404)


def error_500(request):
    return render(request, "errors/500.html", status=500)
