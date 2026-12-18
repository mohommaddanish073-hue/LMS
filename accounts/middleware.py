"""Force students to add a profile picture before using the portal."""

from django.conf import settings
from django.shortcuts import redirect
from django.urls import reverse


class RequireProfilePictureMiddleware:
    """Send students without a profile picture to the setup page."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = request.user
        if user.is_authenticated and user.is_student_user:
            path = request.path_info
            allowed = {reverse("profile_picture"), reverse("logout")}
            if (
                path not in allowed
                and not path.startswith(settings.STATIC_URL)
                and not path.startswith(settings.MEDIA_URL)
            ):
                profile = getattr(user, "student_profile", None)
                if profile is not None and not profile.profile_picture:
                    return redirect("profile_picture")
        return self.get_response(request)
