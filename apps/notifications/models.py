from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.core.models import TimeStampedModel, UUIDModel


class NotificationTemplate(TimeStampedModel):
    """Editable message templates. Bodies use Django template syntax with *non-sensitive* variables only."""

    code = models.SlugField(max_length=60)
    language = models.CharField(max_length=5, choices=settings.LANGUAGES, default="en")
    subject = models.CharField(max_length=150)
    body = models.TextField()
    send_email = models.BooleanField(default=True)
    send_sms = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["code", "language"]
        constraints = [models.UniqueConstraint(fields=["code", "language"], name="uniq_template_lang")]

    def __str__(self):
        return f"{self.code} [{self.language}]"


class Notification(UUIDModel):
    class Level(models.TextChoices):
        INFO = "info", _("Information")
        ACTION = "action", _("Action required")
        SUCCESS = "success", _("Success")
        WARNING = "warning", _("Warning")
        SECURITY = "security", _("Security")

    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    code = models.CharField(max_length=60)
    level = models.CharField(max_length=10, choices=Level.choices, default=Level.INFO)
    title = models.CharField(max_length=150)
    body = models.TextField(blank=True)
    link = models.CharField(max_length=255, blank=True)
    dedupe_key = models.CharField(max_length=120, blank=True,
                                  help_text="Idempotency key: the same event never notifies a user twice")
    is_read = models.BooleanField(default=False)
    read_at = models.DateTimeField(null=True, blank=True)
    email_sent_at = models.DateTimeField(null=True, blank=True)
    sms_sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["recipient", "is_read", "-created_at"])]
        constraints = [models.UniqueConstraint(fields=["recipient", "dedupe_key"], condition=~models.Q(dedupe_key=""),
                                               name="uniq_notification_dedupe")]
