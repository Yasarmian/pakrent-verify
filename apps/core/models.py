"""Shared base models and platform-wide configuration."""
import uuid

from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class UUIDModel(TimeStampedModel):
    """UUID primary key for every externally exposed resource (no sequential IDs in URLs)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    class Meta:
        abstract = True


class VerificationStatus(models.TextChoices):
    """Shared status vocabulary for identity, property, legal and police verification.

    SIMULATED_APPROVAL and OFFICIALLY_CONFIRMED are deliberately distinct values; nothing in the
    code base converts one into the other.
    """

    NOT_SUBMITTED = "NOT_SUBMITTED", _("Not submitted")
    PENDING = "PENDING", _("Pending")
    UNDER_REVIEW = "UNDER_REVIEW", _("Under review")
    ADDITIONAL_INFORMATION_REQUIRED = "ADDITIONAL_INFORMATION_REQUIRED", _("Additional information required")
    MANUALLY_REVIEWED = "MANUALLY_REVIEWED", _("Manually reviewed (not official)")
    SIMULATED_APPROVAL = "SIMULATED_APPROVAL", _("Simulated approval (demonstration)")
    OFFICIALLY_CONFIRMED = "OFFICIALLY_CONFIRMED", _("Officially confirmed")
    REJECTED = "REJECTED", _("Rejected")
    REVOKED = "REVOKED", _("Revoked")


OPEN_VERIFICATION_STATUSES = {
    VerificationStatus.PENDING,
    VerificationStatus.UNDER_REVIEW,
    VerificationStatus.ADDITIONAL_INFORMATION_REQUIRED,
}
POSITIVE_VERIFICATION_STATUSES = {
    VerificationStatus.MANUALLY_REVIEWED,
    VerificationStatus.SIMULATED_APPROVAL,
    VerificationStatus.OFFICIALLY_CONFIRMED,
}


class SystemSetting(TimeStampedModel):
    """Key/value operational settings editable by system administrators (non-secret values only)."""

    key = models.SlugField(max_length=80, unique=True)
    value = models.JSONField(default=dict, blank=True)
    description = models.CharField(max_length=255, blank=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ["key"]

    def __str__(self):
        return self.key

    @classmethod
    def get(cls, key, default=None):
        row = cls.objects.filter(key=key).only("value").first()
        return row.value if row else default


class ContactMessage(UUIDModel):
    name = models.CharField(max_length=120)
    email = models.EmailField()
    subject = models.CharField(max_length=150)
    message = models.TextField(max_length=3000)
    handled = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]


class IdempotencyRecord(models.Model):
    """Stores the first response of a critical API operation keyed by the client's Idempotency-Key."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    key = models.CharField(max_length=80)
    scope = models.CharField(max_length=120)
    status_code = models.PositiveSmallIntegerField()
    response_body = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "key", "scope"], name="uniq_idempotency_key")]
