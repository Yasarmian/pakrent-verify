import uuid

from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


class AuditLog(models.Model):
    """Append-only, hash-chained audit trail.

    Each row stores `prev_hash` and `entry_hash = SHA256(prev_hash || canonical(row))`. Edits or deletions break
    the chain and are detected by `manage.py verify_audit_chain`. On PostgreSQL a trigger additionally rejects
    UPDATE/DELETE. This makes tampering *evident*, not impossible: a database superuser could rewrite the whole
    chain, which is why signed checkpoints are exported outside the database (see AuditCheckpoint).
    """

    class Outcome(models.TextChoices):
        SUCCESS = "SUCCESS", _("Success")
        FAILURE = "FAILURE", _("Failure")
        DENIED = "DENIED", _("Denied")

    id = models.BigAutoField(primary_key=True)
    event_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    # DO_NOTHING + no FK constraint: audit rows outlive (anonymised) users and are never rewritten.
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.DO_NOTHING,
                              related_name="+", db_constraint=False)
    actor_label = models.CharField(max_length=80, blank=True, help_text="Masked actor identifier at event time")
    actor_role = models.CharField(max_length=32, blank=True)
    action = models.CharField(max_length=80, db_index=True)
    target_type = models.CharField(max_length=60, blank=True)
    target_id = models.CharField(max_length=64, blank=True, db_index=True)
    target_ref = models.CharField(max_length=80, blank=True)
    outcome = models.CharField(max_length=8, choices=Outcome.choices, default=Outcome.SUCCESS)
    correlation_id = models.CharField(max_length=64, blank=True)
    ip_prefix = models.CharField(max_length=45, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(db_index=True)
    prev_hash = models.CharField(max_length=64)
    entry_hash = models.CharField(max_length=64, unique=True)

    class Meta:
        ordering = ["-id"]
        indexes = [models.Index(fields=["target_type", "target_id"]), models.Index(fields=["actor", "created_at"])]

    def __str__(self):
        return f"{self.created_at:%Y-%m-%d %H:%M} {self.action} {self.outcome}"


class AuditCheckpoint(models.Model):
    """HMAC-signed snapshot of the chain head. Export these (e.g. to separate object storage or email) so that
    a rewritten chain no longer matches an independently held checkpoint."""

    id = models.BigAutoField(primary_key=True)
    last_entry_id = models.BigIntegerField()
    last_entry_hash = models.CharField(max_length=64)
    entry_count = models.BigIntegerField()
    signature = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]


class SecurityEvent(models.Model):
    class Severity(models.TextChoices):
        INFO = "INFO", _("Info")
        WARNING = "WARNING", _("Warning")
        HIGH = "HIGH", _("High")

    class Kind(models.TextChoices):
        LOGIN_FAILED = "LOGIN_FAILED", _("Failed login")
        ACCOUNT_LOCKED = "ACCOUNT_LOCKED", _("Account locked")
        MFA_FAILED = "MFA_FAILED", _("MFA failure")
        OTP_EXHAUSTED = "OTP_EXHAUSTED", _("OTP attempts exhausted")
        RATE_LIMITED = "RATE_LIMITED", _("Rate limited")
        ACCESS_DENIED = "ACCESS_DENIED", _("Access denied")
        UPLOAD_REJECTED = "UPLOAD_REJECTED", _("Upload rejected or quarantined")
        PASSWORD_CHANGED = "PASSWORD_CHANGED", _("Password changed")
        SESSION_REVOKED = "SESSION_REVOKED", _("Session revoked")
        PRIVILEGE_ESCALATION = "PRIVILEGE_ESCALATION", _("Privilege escalation attempt")
        ACCOUNT_SUSPENDED = "ACCOUNT_SUSPENDED", _("Account suspended")
        NEW_LOGIN = "NEW_LOGIN", _("New sign-in")

    id = models.BigAutoField(primary_key=True)
    kind = models.CharField(max_length=24, choices=Kind.choices, db_index=True)
    severity = models.CharField(max_length=8, choices=Severity.choices, default=Severity.INFO)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                             related_name="security_events")
    ip_prefix = models.CharField(max_length=45, blank=True)
    details = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    resolved = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]
