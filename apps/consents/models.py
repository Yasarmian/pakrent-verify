from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from apps.core.models import UUIDModel


class VersionViewRecord(models.Model):
    """Evidence that a user opened the full text of a specific version before consenting."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    version = models.ForeignKey("agreements.AgreementVersion", on_delete=models.CASCADE, related_name="views")
    first_viewed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "version"], name="uniq_version_view")]


class ConsentRecord(UUIDModel):
    """Electronic consent to one exact agreement version (bound to its SHA-256 content hash).

    This is *electronic consent*. It is not a cryptographic digital signature, not an advanced electronic
    signature under the Electronic Transactions Ordinance 2002, and not notarisation.
    """

    class Method(models.TextChoices):
        OTP = "OTP_CONFIRMATION", _("Explicit acceptance + one-time code")
        REAUTH = "PASSWORD_REAUTH", _("Explicit acceptance + password re-authentication")

    class SignatureKind(models.TextChoices):
        NONE = "NONE", _("No signature image")
        TYPED = "TYPED", _("Typed name (presentation only)")
        DRAWN = "DRAWN", _("Drawn image (presentation only)")

    agreement = models.ForeignKey("agreements.RentalAgreement", on_delete=models.PROTECT, related_name="consents")
    version = models.ForeignKey("agreements.AgreementVersion", on_delete=models.PROTECT, related_name="consents")
    party = models.ForeignKey("agreements.AgreementParty", on_delete=models.PROTECT, related_name="consents")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="consents")
    content_hash = models.CharField(max_length=64)
    consented_at = models.DateTimeField()
    method = models.CharField(max_length=20, choices=Method.choices)
    verification_method = models.CharField(max_length=60, help_text="e.g. sms-otp, email-otp, password")
    evidence = models.JSONField(default=dict, help_text="Statement hash, view time, challenge id - no secrets")
    ip_prefix = models.CharField(max_length=45, blank=True)
    user_agent = models.CharField(max_length=200, blank=True)
    receipt_number = models.CharField(max_length=32, unique=True)
    idempotency_key = models.CharField(max_length=80, blank=True)
    signature_kind = models.CharField(max_length=8, choices=SignatureKind.choices, default=SignatureKind.NONE)
    typed_signature = models.CharField(max_length=150, blank=True)
    is_valid = models.BooleanField(default=True)
    invalidated_at = models.DateTimeField(null=True, blank=True)
    invalidated_reason = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-consented_at"]
        constraints = [
            models.UniqueConstraint(fields=["version", "user"], condition=Q(is_valid=True), name="one_valid_consent"),
            models.UniqueConstraint(fields=["user", "idempotency_key"], condition=~Q(idempotency_key=""),
                                    name="uniq_consent_idempotency"),
        ]
