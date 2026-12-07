"""Legal review requests and the shared decision log for every verification type."""
from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from apps.core.models import UUIDModel, VerificationStatus


class LegalVerificationRequest(UUIDModel):
    agreement = models.ForeignKey("agreements.RentalAgreement", on_delete=models.PROTECT, related_name="legal_requests")
    version = models.ForeignKey("agreements.AgreementVersion", on_delete=models.PROTECT, related_name="legal_requests")
    district = models.ForeignKey("jurisdictions.District", on_delete=models.PROTECT)
    assigned_officer = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                         related_name="legal_queue")
    status = models.CharField(max_length=40, choices=VerificationStatus.choices, default=VerificationStatus.PENDING)
    provider = models.CharField(max_length=20, default="manual")
    legal_reference = models.CharField(max_length=80, blank=True,
                                       help_text="Notary register / attestation reference recorded by the reviewer")
    notary_attestation_recorded = models.BooleanField(default=False)
    submitted_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-submitted_at"]
        constraints = [models.UniqueConstraint(
            fields=["version"], condition=Q(status__in=["PENDING", "UNDER_REVIEW", "ADDITIONAL_INFORMATION_REQUIRED"]),
            name="one_open_legal_request_per_version")]

    @property
    def reference(self):
        return self.agreement.reference


class VerificationDecision(UUIDModel):
    """Every decision on any verification request, linked to the exact agreement version where relevant."""

    class Kind(models.TextChoices):
        IDENTITY = "IDENTITY", _("Identity")
        PROPERTY = "PROPERTY", _("Property ownership")
        LEGAL = "LEGAL", _("Legal review")
        POLICE = "POLICE", _("Police registration")

    class Decision(models.TextChoices):
        START_REVIEW = "START_REVIEW", _("Start review")
        APPROVE = "APPROVE", _("Approve")
        REJECT = "REJECT", _("Reject")
        REQUEST_CORRECTION = "REQUEST_CORRECTION", _("Request correction / more information")

    kind = models.CharField(max_length=10, choices=Kind.choices)
    decision = models.CharField(max_length=20, choices=Decision.choices)
    resulting_status = models.CharField(max_length=40, choices=VerificationStatus.choices)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    reason = models.TextField(max_length=1500, blank=True)
    reference_number = models.CharField(max_length=80, blank=True)
    is_simulated = models.BooleanField(default=False)
    agreement_version = models.ForeignKey("agreements.AgreementVersion", null=True, blank=True, on_delete=models.PROTECT,
                                          related_name="decisions")
    identity_request = models.ForeignKey("identities.IdentityVerificationRequest", null=True, blank=True,
                                         on_delete=models.CASCADE, related_name="decisions")
    property_request = models.ForeignKey("properties.PropertyVerificationRequest", null=True, blank=True,
                                         on_delete=models.CASCADE, related_name="decisions")
    legal_request = models.ForeignKey(LegalVerificationRequest, null=True, blank=True, on_delete=models.CASCADE,
                                      related_name="decisions")
    police_request = models.ForeignKey("registrations.PoliceRegistrationRequest", null=True, blank=True,
                                       on_delete=models.CASCADE, related_name="decisions")

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(condition=~Q(decision__in=["REJECT", "REQUEST_CORRECTION"]) | ~Q(reason=""),
                                   name="decision_reason_required"),
            models.CheckConstraint(condition=~Q(is_simulated=True, resulting_status="OFFICIALLY_CONFIRMED"),
                                   name="simulated_never_official"),
        ]
