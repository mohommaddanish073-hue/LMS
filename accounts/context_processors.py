"""Global template context: library settings and navigation badges."""
from django.utils.functional import SimpleLazyObject

from .permissions import is_admin, is_student


def library_context(request):
    from dashboard.models import LibrarySettings
    from notifications.models import Notification

    user = getattr(request, "user", None)
    authenticated = bool(user and user.is_authenticated)

    def unread_count():
        return Notification.objects.filter(user=user, is_read=False).count() if authenticated else 0

    def pending_requests():
        if not authenticated or not is_admin(user):
            return 0
        from circulation.models import BookRequest

        return BookRequest.objects.filter(status=BookRequest.Status.PENDING).count()

    return {
        "library": SimpleLazyObject(LibrarySettings.load),
        "currency": "₹",
        "is_admin_user": is_admin(user),
        "is_student_user": is_student(user),
        "unread_notifications": SimpleLazyObject(unread_count),
        "pending_request_count": SimpleLazyObject(pending_requests),
    }
