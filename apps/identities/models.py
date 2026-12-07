from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from apps.core.crypto import EncryptedTextField, keyed_hash
from apps.core.models import UUIDModel, VerificationStatus
from apps.core.validators import mask_cnic


class IdentityRecord(UUIDModel):
    """A person's identity claim. The identity number is encrypted at rest; a keyed hash enables duplicate
    detection without storing or indexing the plaintext. Only the last digit is shown in the UI."""

    class DocumentType(models.TextChoices):
        CNIC = "CNIC", _("CNIC")
        SNIC = "SNIC", _("Smart NIC")
        NICOP = "NICOP", _("NICOP")
        POC = "POC", _("Pakistan Origin Card")
        PASSPORT = "PASSPORT", _("Passport (foreign national)")

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="identity")
    document_type = models.CharField(max_length=10, choices=DocumentType.choices, default=DocumentType.CNIC)
    identity_number_encrypted = EncryptedTextField(db_column="identity_number_enc")
    identity_number_hash = models.CharField(max_length=64)
    identity_last_digits = models.CharField(max_length=4)
    name_on_document = models.CharField(max_length=150)
    date_of_birth = models.DateField(null=True, blank=True, help_text="Only collected where required")
    status = models.CharField(max_length=40, choices=VerificationStatus.choices,
                              default=VerificationStatus.NOT_SUBMITTED)
    provider = models.CharField(max_length=20, blank=True)
    provider_reference = models.CharField(max_length=80, blank=True)
    verified_at = models.DateTimeField(null=True, blank=True)
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                 related_name="+")
    rejection_reason = models.CharField(max_length=255, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["document_type", "identity_number_hash"],
                                    condition=~Q(status="REJECTED"), name="uniq_identity_number"),
        ]
        indexes = [models.Index(fields=["status"])]

    @property
    def cnic(self):
        return self.identity_number_encrypted

    def set_identity_number(self, value):
        self.identity_number_encrypted = value
        self.identity_number_hash = keyed_hash(value, f"identity:{self.document_type}")
        self.identity_last_digits = value[-4:]

    @property
    def masked_number(self):
        if self.document_type in ("CNIC", "SNIC", "NICOP"):
            return mask_cnic("00000-0000000-" + self.identity_last_digits[-1])
        return "****" + self.identity_last_digits


class IdentityVerificationRequest(UUIDModel):
    identity = models.ForeignKey(IdentityRecord, on_delete=models.CASCADE, related_name="requests")
    submitted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    method = models.CharField(max_length=20, choices=[("contact", _("Contact verification")),
                                                      ("manual", _("Manual document review")),
                                                      ("mock", _("Simulated verification")),
                                                      ("nadra", _("Authorised NADRA verification"))])
    status = models.CharField(max_length=40, choices=VerificationStatus.choices, default=VerificationStatus.PENDING)
    assigned_reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                          related_name="identity_reviews")
    provider_reference = models.CharField(max_length=80, blank=True)
    is_simulated = models.BooleanField(default=False)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(
            fields=["identity"], condition=Q(status__in=["PENDING", "UNDER_REVIEW", "ADDITIONAL_INFORMATION_REQUIRED"]),
            name="one_open_identity_request")]
