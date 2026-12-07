"""Electronic consent: view -> explicit acceptance -> OTP bound to the exact version hash -> receipt."""
import hashlib
import secrets

from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.accounts.models import OTPChallenge
from apps.accounts.services import issue_otp, verify_otp
from apps.agreements.models import AgreementStatus as S
from apps.agreements.services import after_consent, lock_agreement, party_for
from apps.audit import services as audit
from apps.core.exceptions import AuthorizationError, DomainError, TransitionError
from apps.core.ratelimit import truncated_ip
from apps.notifications.services import notify_many

from .models import ConsentRecord, VersionViewRecord

CONSENT_STATEMENT = (
    "I have read the complete agreement shown to me (reference {reference}, version {version}, content hash "
    "{hash}). I confirm and accept these terms electronically. I understand that this electronic consent is "
    "not notarisation, not official police registration, and does not replace any signature, stamp duty or "
    "attestation that the law may require."
)


def consent_statement(agreement, version):
    return CONSENT_STATEMENT.format(reference=agreement.reference, version=version.version_number,
                                    hash=version.content_hash[:16])


def _context_hash(version):
    return hashlib.sha256(f"consent:{version.pk}:{version.content_hash}".encode()).hexdigest()


def _check_can_consent(user, agreement):
    party = party_for(user, agreement)
    if party is None or not party.is_signatory or party.status != "ACCEPTED":
        raise AuthorizationError(_("Only signatory parties can confirm this agreement."))
    if agreement.status != S.AWAITING_PARTY_CONSENT:
        raise TransitionError(_("The agreement is not awaiting confirmation."))
    version = agreement.current_version
    if version is None or version.status != "LOCKED":
        raise TransitionError(_("There is no locked version to confirm."))
    if party.is_tenant_side and party.reviewed_version_id != version.pk:
        raise TransitionError(_("Review and accept the proposed terms first."))
    if not VersionViewRecord.objects.filter(user=user, version=version).exists():
        raise DomainError(_("Open and read the full agreement before confirming."), code="not_viewed")
    return party, version


def start_consent(user, agreement, request=None):
    """Issue an OTP bound to the current version. Returns (challenge, code) - code only for delivery."""
    _party, version = _check_can_consent(user, agreement)
    if ConsentRecord.objects.filter(version=version, user=user, is_valid=True).exists():
        raise DomainError(_("You have already confirmed this version."), code="already_consented")
    challenge, code = issue_otp(user, OTPChallenge.Purpose.CONSENT, context_hash=_context_hash(version),
                                channel="sms" if user.mobile_number else "email")
    audit.record("consent.challenge_issued", actor=user, target=agreement, request=request,
                 metadata={"version": version.version_number})
    return challenge, code


def give_consent(user, agreement, *, version_id, content_hash, otp_code, accepted_statement,
                 typed_signature="", idempotency_key="", request=None):
    """Record consent. The OTP is checked in its own committed step first, so failed attempts count towards the
    attempt limit even though the consent transaction below is rolled back on error."""
    if idempotency_key:
        existing = ConsentRecord.objects.filter(user=user, idempotency_key=idempotency_key[:80]).first()
        if existing:
            return existing
    _party, version = _check_can_consent(user, agreement)
    if str(version.pk) != str(version_id) or version.content_hash != (content_hash or ""):
        audit.record("consent.version_mismatch", actor=user, target=agreement, outcome="DENIED", request=request)
        raise DomainError(_("The agreement changed while you were reviewing it. Reload and review it again."),
                          code="version_mismatch")
    if not accepted_statement:
        raise DomainError(_("You must explicitly accept the consent statement."), code="statement_required")
    challenge = verify_otp(user, OTPChallenge.Purpose.CONSENT, otp_code, context_hash=_context_hash(version),
                           request=request)
    return _record_consent(user, agreement, challenge, version_id=version_id, content_hash=content_hash,
                           typed_signature=typed_signature, idempotency_key=idempotency_key, request=request)


@transaction.atomic
def _record_consent(user, agreement, challenge, *, version_id, content_hash, typed_signature, idempotency_key,
                    request):
    agreement = lock_agreement(agreement)
    if idempotency_key:
        existing = ConsentRecord.objects.filter(user=user, idempotency_key=idempotency_key[:80]).first()
        if existing:
            return existing  # replayed request: same result, no duplicate record
    party, version = _check_can_consent(user, agreement)
    if str(version.pk) != str(version_id) or version.content_hash != (content_hash or ""):
        audit.record("consent.version_mismatch", actor=user, target=agreement, outcome="DENIED", request=request)
        raise DomainError(_("The agreement changed while you were reviewing it. Reload and review it again."),
                          code="version_mismatch")
    if challenge.context_hash != _context_hash(version):  # version changed between OTP check and lock
        raise DomainError(_("The agreement changed while you were reviewing it. Reload and review it again."),
                          code="version_mismatch")
    viewed = VersionViewRecord.objects.get(user=user, version=version)
    statement = consent_statement(agreement, version)
    try:
        with transaction.atomic():
            record = ConsentRecord.objects.create(
                agreement=agreement, version=version, party=party, user=user, content_hash=version.content_hash,
                consented_at=timezone.now(), method=ConsentRecord.Method.OTP,
                verification_method=f"{challenge.channel}-otp",
                evidence={"statement_sha256": hashlib.sha256(statement.encode()).hexdigest(),
                          "viewed_at": viewed.first_viewed_at.isoformat(), "challenge_id": str(challenge.pk),
                          "party_role": party.role},
                ip_prefix=truncated_ip(request) if request else "",
                user_agent=(request.META.get("HTTP_USER_AGENT", "")[:200] if request else ""),
                receipt_number="CR-" + secrets.token_hex(6).upper(), idempotency_key=idempotency_key[:80],
                signature_kind="TYPED" if typed_signature.strip() else "NONE",
                typed_signature=typed_signature.strip()[:150],
            )
    except IntegrityError as exc:
        raise DomainError(_("You have already confirmed this version."), code="already_consented") from exc
    audit.record("consent.recorded", actor=user, target=agreement, request=request,
                 metadata={"version": version.version_number, "receipt": record.receipt_number,
                           "hash": version.content_hash})
    notify_many([p.user for p in agreement.parties.select_related("user") if p.user_id and p.user_id != user.pk]
                + [agreement.prepared_by_dealer], "consent_recorded",
                {"name": user.full_name, "version": version.version_number, "reference": agreement.reference},
                link=f"/agreements/{agreement.pk}/")
    after_consent(agreement, user, request=request)
    return record


def invalidate_consents(version, reason):
    return ConsentRecord.objects.filter(version=version, is_valid=True).update(
        is_valid=False, invalidated_at=timezone.now(), invalidated_reason=reason[:255])
