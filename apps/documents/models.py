"""Private document storage.

Design decision (ADR-006): IdentityDocuments, PropertyDocuments and SupportingDocuments share one table,
`StoredDocument`, with a category and nullable owner links. They have identical security requirements
(validation, hashing, scanning, access control, retention), so one implementation avoids triplicated code.
"""
import secrets
import uuid

from django.conf import settings
from django.core.files.storage import storages
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from apps.core.models import UUIDModel


def private_storage():
    return storages["private"]


def stored_document_path(instance, filename):
    # Random, non-guessable names; the original filename is never used on disk.
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else "bin"
    return f"documents/{instance.created_at:%Y/%m}/{uuid.uuid4().hex}.{ext}" if instance.created_at else \
        f"documents/{uuid.uuid4().hex}.{ext}"


def generated_document_path(instance, filename):
    return f"generated/{uuid.uuid4().hex}.pdf"


class DocumentCategory(models.TextChoices):
    CNIC_FRONT = "CNIC_FRONT", _("CNIC front")
    CNIC_BACK = "CNIC_BACK", _("CNIC back")
    ALT_IDENTITY = "ALT_IDENTITY", _("Alternative identity document")
    OWNERSHIP = "OWNERSHIP", _("Property ownership document")
    PROPERTY_PHOTO = "PROPERTY_PHOTO", _("Property photograph")
    AUTHORIZATION_LETTER = "AUTHORIZATION_LETTER", _("Authorisation letter")
    PREVIOUS_AGREEMENT = "PREVIOUS_AGREEMENT", _("Previous rental agreement")
    STAMP_PAPER = "STAMP_PAPER", _("Stamp paper / e-stamp evidence")
    WITNESS_DOCUMENT = "WITNESS_DOCUMENT", _("Witness / reference document")
    LEGAL_ATTESTED = "LEGAL_ATTESTED", _("Legally attested document")
    PROFESSIONAL_LICENSE = "PROFESSIONAL_LICENSE", _("Professional authorisation")
    TERMINATION_EVIDENCE = "TERMINATION_EVIDENCE", _("Termination evidence")
    SIGNATURE_IMAGE = "SIGNATURE_IMAGE", _("Signature image")
    OTHER = "OTHER", _("Other supporting document")


IDENTITY_CATEGORIES = {DocumentCategory.CNIC_FRONT, DocumentCategory.CNIC_BACK, DocumentCategory.ALT_IDENTITY}


class StoredDocument(UUIDModel):
    class ScanStatus(models.TextChoices):
        PENDING = "PENDING", _("Pending scan")
        CLEAN = "CLEAN", _("Passed checks")
        QUARANTINED = "QUARANTINED", _("Quarantined")

    category = models.CharField(max_length=24, choices=DocumentCategory.choices)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="uploaded_documents")
    file = models.FileField(upload_to=stored_document_path, storage=private_storage, max_length=255)
    display_name = models.CharField(max_length=120, help_text="Sanitised label shown to authorised users")
    content_type = models.CharField(max_length=60)
    size_bytes = models.PositiveIntegerField()
    sha256 = models.CharField(max_length=64, db_index=True)
    scan_status = models.CharField(max_length=12, choices=ScanStatus.choices, default=ScanStatus.PENDING)
    scan_detail = models.CharField(max_length=255, blank=True)
    version = models.PositiveSmallIntegerField(default=1)
    supersedes = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    is_current = models.BooleanField(default=True)
    retention_until = models.DateField(null=True, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True)
    # Owner links (exactly one is normally set)
    identity = models.ForeignKey("identities.IdentityRecord", null=True, blank=True, on_delete=models.CASCADE,
                                 related_name="documents")
    property = models.ForeignKey("properties.Property", null=True, blank=True, on_delete=models.CASCADE,
                                 related_name="documents")
    agreement = models.ForeignKey("agreements.RentalAgreement", null=True, blank=True, on_delete=models.CASCADE,
                                  related_name="documents")
    legal_request = models.ForeignKey("verification.LegalVerificationRequest", null=True, blank=True,
                                      on_delete=models.CASCADE, related_name="documents")
    termination_request = models.ForeignKey("agreements.TerminationRequest", null=True, blank=True,
                                            on_delete=models.CASCADE, related_name="documents")
    professional_profile = models.ForeignKey("accounts.ProfessionalProfile", null=True, blank=True,
                                             on_delete=models.CASCADE, related_name="documents")

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.CheckConstraint(condition=Q(size_bytes__gt=0), name="document_nonempty")]

    def __str__(self):
        return f"{self.get_category_display()} ({self.display_name})"


class GeneratedDocument(UUIDModel):
    """A platform-generated, finalised PDF. Immutable: never regenerated or overwritten once created."""

    class DocType(models.TextChoices):
        AGREEMENT = "AGREEMENT", _("Rental agreement")
        REGISTRATION_ACK = "REGISTRATION_ACK", _("Registration acknowledgment")
        TERMINATION_ACK = "TERMINATION_ACK", _("Termination acknowledgment")
        RENEWAL_ACK = "RENEWAL_ACK", _("Renewal acknowledgment")

    class Status(models.TextChoices):
        VALID = "VALID", _("Valid")
        SUPERSEDED = "SUPERSEDED", _("Superseded")
        REVOKED = "REVOKED", _("Revoked")

    agreement = models.ForeignKey("agreements.RentalAgreement", on_delete=models.PROTECT, related_name="generated_documents")
    version = models.ForeignKey("agreements.AgreementVersion", on_delete=models.PROTECT, related_name="generated_documents")
    doc_type = models.CharField(max_length=20, choices=DocType.choices)
    language = models.CharField(max_length=5, default="en")
    file = models.FileField(upload_to=generated_document_path, storage=private_storage, max_length=255)
    sha256 = models.CharField(max_length=64, unique=True)
    size_bytes = models.PositiveIntegerField()
    generated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    is_demonstration = models.BooleanField(default=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.VALID)
    status_reason = models.CharField(max_length=255, blank=True)
    status_changed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["version", "doc_type", "language"],
                                               name="one_canonical_document_per_version")]

    def __str__(self):
        return f"{self.get_doc_type_display()} {self.agreement.reference} v{self.version.version_number}"


class DocumentVerificationToken(models.Model):
    """Unpredictable public token embedded in the QR code. Only its SHA-256 is used for lookup."""

    id = models.BigAutoField(primary_key=True)
    document = models.OneToOneField(GeneratedDocument, on_delete=models.PROTECT, related_name="verification_token")
    token_hash = models.CharField(max_length=64, unique=True)
    token_hint = models.CharField(max_length=8, help_text="First characters for support lookups")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    check_count = models.PositiveIntegerField(default=0)
    last_checked_at = models.DateTimeField(null=True, blank=True)

    @staticmethod
    def new_token():
        return secrets.token_urlsafe(32)
