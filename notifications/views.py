"""Notification centre for signed-in users."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .models import Notification


@login_required
def notification_list(request):
    filter_by = request.GET.get("filter", "all")
    if filter_by not in ("all", "unread", "read"):
        filter_by = "all"

    notifications = Notification.objects.filter(user=request.user)
    if filter_by == "unread":
        notifications = notifications.filter(is_read=False)
    elif filter_by == "read":
        notifications = notifications.filter(is_read=True)

    page_obj = Paginator(notifications, 15).get_page(request.GET.get("page"))
    unread_count = Notification.objects.filter(
        user=request.user, is_read=False
    ).count()

    return render(
        request,
        "notifications/list.html",
        {
            "page_obj": page_obj,
            "filter_by": filter_by,
            "unread_count": unread_count,
            "total_count": Notification.objects.filter(user=request.user).count(),
        },
    )


@login_required
@require_POST
def mark_read(request, pk):
    notification = get_object_or_404(Notification, pk=pk, user=request.user)
    if not notification.is_read:
        notification.is_read = True
        notification.save(update_fields=["is_read"])
    target = request.POST.get("next")
    if target and target.startswith("/") and not target.startswith("//"):
        return redirect(target)
    return redirect("notifications")


@login_required
@require_POST
def mark_all_read(request):
    updated = Notification.objects.filter(user=request.user, is_read=False).update(
        is_read=True
    )
    if updated:
        messages.success(request, f"Marked {updated} notification(s) as read.")
    else:
        messages.info(request, "You have no unread notifications.")
    return redirect("notifications")
