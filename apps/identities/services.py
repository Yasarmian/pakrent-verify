from django.db import IntegrityError, transaction
from django.utils.translation import gettext as _

from apps.audit import services as audit
from apps.core.exceptions import DomainError
from apps.core.models import POSITIVE_VERIFICATION_STATUSES, VerificationStatus as VS
from apps.core.validators import normalize_cnic
from apps.documents.models import DocumentCategory
from apps.notifications.services import notify
from integrations.identity.providers import ProviderNotAvailable, get_identity_provider

from .models import IdentityRecord, IdentityVerificationRequest

NIC_TYPES = {"CNIC", "SNIC", "NICOP"}


@transaction.atomic
def save_identity(user, *, document_type, identity_number, name_on_document, date_of_birth=None, request=None):
    if document_type in NIC_TYPES:
        identity_number = normalize_cnic(identity_number)
    else:
        identity_number = (identity_number or "").strip().upper()
        if not (5 <= len(identity_number) <= 20) or not identity_number.isalnum():
            raise DomainError(_("Enter a valid document number."))
    record = IdentityRecord.objects.select_for_update().filter(user=user).first()
    if record and record.status in (VS.PENDING, VS.UNDER_REVIEW):
        raise DomainError(_("Your identity is under review and cannot be changed now."))
    record = record or IdentityRecord(user=user)
    changed = record._state.adding or record.cnic != identity_number or record.document_type != document_type
    record.document_type = document_type
    record.set_identity_number(identity_number)
    record.name_on_document = name_on_document.strip()[:150]
    record.date_of_birth = date_of_birth
    if changed and record.status in POSITIVE_VERIFICATION_STATUSES | {VS.REJECTED, VS.ADDITIONAL_INFORMATION_REQUIRED}:
        record.status = VS.NOT_SUBMITTED  # a changed number must be verified again
        record.verified_at = None
    try:
        with transaction.atomic():
            record.save()
    except IntegrityError as exc:
        raise DomainError(_("This identity number is already registered to another account.")) from exc
    audit.record("identity.saved", actor=user, target=record, request=request,
                 metadata={"document_type": document_type, "changed": changed})
    return record


@transaction.atomic
def submit_identity_verification(user, request=None):
    from apps.verification.services import pick_legal_reviewer

    record = IdentityRecord.objects.select_for_update().filter(user=user).first()
    if record is None:
        raise DomainError(_("Enter your identity details first."))
    if not user.contact_verified:
        raise DomainError(_("Verify your email address and mobile number before identity verification."))
    if record.status in (VS.PENDING, VS.UNDER_REVIEW) or record.status in POSITIVE_VERIFICATION_STATUSES:
        raise DomainError(_("Identity verification has already been submitted."))
    docs = set(record.documents.filter(is_current=True, scan_status="CLEAN").values_list("category", flat=True))
    needed = {DocumentCategory.CNIC_FRONT, DocumentCategory.CNIC_BACK} if record.document_type in NIC_TYPES \
        else {DocumentCategory.ALT_IDENTITY}
    if not needed <= docs:
        raise DomainError(_("Upload the required identity document images first."))
    provider = get_identity_provider()
    try:
        result = provider.submit(record)
    except ProviderNotAvailable as exc:
        raise DomainError(str(exc)) from exc
    req = IdentityVerificationRequest(identity=record, submitted_by=user, method=result.provider,
                                      status=result.status, provider_reference=result.reference,
                                      is_simulated=result.status == VS.SIMULATED_APPROVAL)
    if result.status == VS.PENDING:
        req.assigned_reviewer = pick_legal_reviewer(getattr(getattr(user, "profile", None), "district", None),
                                                    exclude_ids={user.pk})
    req.save()
    record.status, record.provider, record.provider_reference = result.status, result.provider, result.reference
    record.save()
    audit.record("identity.submitted", actor=user, target=req, request=request,
                 metadata={"provider": result.provider, "status": result.status})
    notify(user, "identity_submitted", {})
    if req.is_simulated:
        notify(user, "identity_decision", {"status": VS(result.status).label}, link="/accounts/identity/")
    return req
