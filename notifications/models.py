"""In-app notifications and administrative activity log."""

from django.conf import settings
from django.db import models
from django.urls import reverse


class Notification(models.Model):
    class Category(models.TextChoices):
        REQUEST = "request", "Book request"
        ISSUE = "issue", "Book issued"
        RETURN = "return", "Book returned"
        DUE = "due", "Due date"
        OVERDUE = "overdue", "Overdue"
        FINE = "fine", "Fine"
        SYSTEM = "system", "Library"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    category = models.CharField(
        max_length=10, choices=Category.choices, default=Category.SYSTEM
    )
    title = models.CharField(max_length=140)
    message = models.TextField(blank=True)
    link = models.CharField(max_length=200, blank=True)
    is_read = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "is_read"])]

    def __str__(self):
        return f"{self.title} → {self.user.username}"

    @property
    def tone(self):
        return {
            "request": "primary",
            "issue": "primary",
            "return": "success",
            "due": "warning",
            "overdue": "danger",
            "fine": "danger",
            "system": "neutral",
        }.get(self.category, "neutral")


class ActivityLog(models.Model):
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="activities",
    )
    action = models.CharField(max_length=80, db_index=True)
    description = models.TextField()
    target = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Activity log entry"
        verbose_name_plural = "Activity log"

    def __str__(self):
        return f"{self.action} — {self.created_at:%d %b %Y %H:%M}"

    @property
    def actor_name(self):
        return self.actor.full_name if self.actor else "System"

    @classmethod
    def record(cls, actor, action, description, target=""):
        return cls.objects.create(
            actor=actor if getattr(actor, "is_authenticated", False) else None,
            action=action,
            description=description,
            target=target[:200],
        )


def notify(user, title, message="", category="system", link=""):
    """Create one in-app notification for a user."""
    return Notification.objects.create(
        user=user,
        title=title[:140],
        message=message,
        category=category,
        link=link or reverse("notifications"),
    )
