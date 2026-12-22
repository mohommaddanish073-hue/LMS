from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.shortcuts import redirect, render
from django.urls import include, path
from django.views.decorators.cache import never_cache

from accounts.permissions import is_admin


@never_cache
def home(request):
    if not request.user.is_authenticated:
        return redirect("login")
    return redirect("admin_dashboard" if is_admin(request.user) else "student_dashboard")


def error_403(request, exception=None):
    return render(request, "403.html", status=403)


def error_404(request, exception=None):
    return render(request, "404.html", status=404)


def error_500(request):
    return render(request, "500.html", status=500)


urlpatterns = [
    path("", home, name="home"),
    path("accounts/", include("accounts.urls")),
    path("django-admin/", admin.site.urls),
    path("", include("dashboard.urls")),
    path("", include("books.urls")),
    path("", include("circulation.urls")),
    path("", include("notifications.urls")),
]
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

handler403 = "config.urls.error_403"
handler404 = "config.urls.error_404"
handler500 = "config.urls.error_500"
