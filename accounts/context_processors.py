"""Global template context: theme, library settings and navigation badges."""

from django.utils.functional import SimpleLazyObject

from .permissions import is_admin, is_student

VALID_THEMES = ("light", "dark")


def library_context(request):
    from dashboard.models import LibrarySettings
    from notifications.models import Notification

    user = getattr(request, "user", None)
    authenticated = bool(user and user.is_authenticated)

    theme = request.session.get("theme")
    if theme not in VALID_THEMES:
        theme = None
    if theme is None:
        if authenticated and user.theme_preference in VALID_THEMES:
            theme = user.theme_preference
        else:
            theme = "light"
        request.session["theme"] = theme

    def _unread_count():
        if not authenticated:
            return 0
        return Notification.objects.filter(user=user, is_read=False).count()

    def _pending_requests():
        if not authenticated or not is_admin(user):
            return 0
        from circulation.models import BookRequest

        return BookRequest.objects.filter(status=BookRequest.Status.PENDING).count()

    def _library():
        return LibrarySettings.load()

    return {
        "theme": theme,
        "library": SimpleLazyObject(_library),
        "currency": "₹",
        "is_admin_user": is_admin(user),
        "is_student_user": is_student(user),
        "unread_notifications": SimpleLazyObject(_unread_count),
        "pending_request_count": SimpleLazyObject(_pending_requests),
    }
