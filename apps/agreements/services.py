"""Agreement lifecycle: creation, versioning, invitations, review, consent hand-off, submission, activation.

All state changes go through `_transition`, which validates the move against ALLOWED_TRANSITIONS, locks the
row (SELECT ... FOR UPDATE), records the audit trail and stamps the reason. Web views and the REST API call
these functions; no business rule lives in a view.
"""
import hashlib
import secrets
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.accounts.roles import RoleCode
from apps.audit import services as audit
from apps.core.crypto import canonical_hash, keyed_hash
from apps.core.exceptions import AuthorizationError, DomainError, TransitionError
from apps.core.models import POSITIVE_VERIFICATION_STATUSES, VerificationStatus as VS
from apps.core.validators import mask_cnic, normalize_cnic
from apps.jurisdictions.models import JurisdictionPolicy
from apps.notifications.services import notify, notify_many
from integrations.email.sender import send_plain_email

from .models import (EDITABLE_STATUSES, OCCUPYING_STATUSES, AgreementInvitation, AgreementParty, AgreementStatus as S,
                     AgreementTemplate, AgreementTerms, AgreementVersion, RentalAgreement, Witness)

ALLOWED_TRANSITIONS = {
    S.DRAFT: {S.INVITATION_SENT, S.AWAITING_TENANT_REVIEW, S.CANCELLED},
    S.INVITATION_SENT: {S.AWAITING_TENANT_REVIEW, S.CORRECTION_REQUESTED, S.DRAFT, S.CANCELLED},
    S.AWAITING_TENANT_REVIEW: {S.AWAITING_PARTY_CONSENT, S.CORRECTION_REQUESTED, S.DRAFT, S.CANCELLED},
    S.CORRECTION_REQUESTED: {S.DRAFT, S.CANCELLED},
    S.AWAITING_PARTY_CONSENT: {S.PARTIES_CONFIRMED, S.CORRECTION_REQUESTED, S.DRAFT, S.CANCELLED},
    S.PARTIES_CONFIRMED: {S.LEGAL_REVIEW_PENDING, S.REGISTRATION_PENDING, S.READY_FOR_ACTIVATION, S.DRAFT,
                          S.CANCELLED},
    S.LEGAL_REVIEW_PENDING: {S.REGISTRATION_PENDING, S.READY_FOR_ACTIVATION, S.CORRECTION_REQUESTED},
    S.REGISTRATION_PENDING: {S.READY_FOR_ACTIVATION, S.CORRECTION_REQUESTED},
    S.READY_FOR_ACTIVATION: {S.ACTIVE, S.CANCELLED},
    S.ACTIVE: {S.RENEWAL_REQUESTED, S.TERMINATION_REQUESTED, S.EXPIRED, S.TERMINATED},
    S.RENEWAL_REQUESTED: {S.ACTIVE, S.EXPIRED, S.TERMINATION_REQUESTED},
    S.TERMINATION_REQUESTED: {S.ACTIVE, S.TERMINATED, S.EXPIRED},
}
REVISABLE_STATUSES = {S.INVITATION_SENT, S.AWAITING_TENANT_REVIEW, S.CORRECTION_REQUESTED,
                      S.AWAITING_PARTY_CONSENT, S.PARTIES_CONFIRMED}
TERM_FIELDS = ["purpose", "currency", "monthly_rent", "security_deposit", "advance_rent", "start_date", "end_date",
               "possession_date", "payment_due_day", "rent_increase_percent", "rent_increase_interval_months",
               "notice_period_days", "utilities_responsibility", "maintenance_responsibility", "usage_restrictions",
               "subletting_allowed", "subletting_conditions", "damage_responsibility", "termination_conditions",
               "additional_conditions"]


# ---------------------------------------------------------------- helpers
def lock_agreement(agreement):
    return RentalAgreement.objects.select_for_update().get(pk=agreement.pk)


def _transition(agreement, to_status, *, actor=None, reason="", request=None, action="status_changed"):
    current = agreement.status
    if to_status not in ALLOWED_TRANSITIONS.get(current, set()):
        audit.record("agreement.transition", actor=actor, target=agreement, outcome="DENIED", request=request,
                     metadata={"from": current, "to": to_status})
        raise TransitionError(_("This action is not allowed while the agreement is '%(s)s'.") %
                              {"s": S(current).label})
    agreement.status = to_status
    agreement.status_reason = reason[:255]
    if to_status in (S.TERMINATED, S.EXPIRED, S.CANCELLED):
        agreement.closed_at = timezone.now()
    agreement.save()
    audit.record(f"agreement.{action}", actor=actor, target=agreement, request=request,
                 metadata={"from": current, "to": to_status, "reason": reason[:150]})
    return agreement


def relation_or_403(user, agreement, allowed):
    from apps.core.authz import agreement_relation

    rel = agreement_relation(user, agreement)
    if rel not in allowed:
        audit.record("agreement.access", actor=user, target=agreement, outcome="DENIED",
                     metadata={"relation": rel or "none"})
        raise AuthorizationError(_("You are not allowed to perform this action on this agreement."))
    return rel


def party_for(user, agreement):
    return agreement.parties.filter(user=user).exclude(status__in=["REMOVED", "REJECTED"]).first()


def active_tenant_parties(agreement):
    return agreement.parties.filter(role__in=["TENANT", "CO_TENANT"]).exclude(status__in=["REMOVED", "REJECTED"])


def signatory_parties(agreement):
    return agreement.parties.filter(is_signatory=True).exclude(status__in=["REMOVED", "REJECTED"])


def stakeholders(agreement):
    users = [p.user for p in agreement.parties.select_related("user") if p.user_id and p.status != "REMOVED"]
    if agreement.prepared_by_dealer_id:
        users.append(agreement.prepared_by_dealer)
    return users


def identity_summary(user):
    ident = getattr(user, "identity", None) if user else None
    if ident is None:
        return {"masked_id": "", "id_binding": "", "id_status": "NOT_SUBMITTED"}
    return {"masked_id": ident.masked_number, "id_binding": ident.identity_number_hash[:16],
            "id_status": ident.status}


def select_template(agreement, purpose):
    qs = AgreementTemplate.objects.filter(is_active=True, language=agreement.language, purpose=purpose)
    return (qs.filter(province=agreement.property.province).order_by("-version").first()
            or qs.filter(province__isnull=True).order_by("-version").first())


def _validate_terms(data):
    rent = Decimal(str(data["monthly_rent"]))
    if rent <= 0:
        raise DomainError(_("Monthly rent must be greater than zero."))
    for field in ("security_deposit", "advance_rent"):
        if Decimal(str(data.get(field) or 0)) < 0:
            raise DomainError(_("Amounts cannot be negative."))
    if data["end_date"] <= data["start_date"]:
        raise DomainError(_("The end date must be after the start date."))
    if (data["end_date"] - data["start_date"]).days > 366 * 10:
        raise DomainError(_("Agreements longer than ten years are not supported."))
    if data.get("possession_date") and data["possession_date"] > data["end_date"]:
        raise DomainError(_("Possession date must fall within the agreement period."))
    due = int(data.get("payment_due_day") or 5)
    if not 1 <= due <= 28:
        raise DomainError(_("Payment due day must be between 1 and 28."))
    inc = Decimal(str(data.get("rent_increase_percent") or 0))
    if not Decimal(0) <= inc <= Decimal(100):
        raise DomainError(_("Rent increase must be between 0 and 100 percent."))


def _check_unit_conflict(unit, start, end, exclude_agreement=None, renewal_of=None):
    if unit.allows_shared_tenancy:
        return
    qs = RentalAgreement.objects.filter(unit=unit, is_exclusive=True, status__in=OCCUPYING_STATUSES,
                                        start_date__lte=end, end_date__gte=start)
    if exclude_agreement is not None:
        qs = qs.exclude(pk=exclude_agreement.pk)
    if renewal_of is not None:
        qs = qs.exclude(pk=renewal_of.pk)
    if qs.exists():
        raise DomainError(_("This unit already has an active exclusive tenancy overlapping these dates."),
                          code="unit_conflict")


# ---------------------------------------------------------------- creation & editing
@transaction.atomic
def create_agreement(actor, *, unit, terms, landlord=None, language="en", renewal_of=None, request=None):
    prop = unit.property
    roles = actor.approved_role_codes()
    if landlord is None:
        landlord = actor
    if prop.landlord_id != landlord.pk:
        raise AuthorizationError(_("The landlord must be the registered owner of this property."))
    dealer = None
    if actor.pk != landlord.pk:
        if RoleCode.PROPERTY_DEALER not in roles:
            raise AuthorizationError(_("Only the landlord or an approved property dealer can create agreements."))
        dealer = actor
    elif RoleCode.LANDLORD not in roles:
        raise AuthorizationError(_("Only landlords can create agreements."))
    if not unit.is_active or not prop.is_active:
        raise DomainError(_("This unit is not available."))
    _validate_terms(terms)
    _check_unit_conflict(unit, terms["start_date"], terms["end_date"], renewal_of=renewal_of)
    agreement = RentalAgreement.objects.create(
        property=prop, unit=unit, landlord=landlord, created_by=actor, prepared_by_dealer=dealer, language=language,
        police_station=prop.police_station, policy=JurisdictionPolicy.for_district(prop.district),
        start_date=terms["start_date"], end_date=terms["end_date"], renewal_of=renewal_of,
        is_exclusive=not unit.allows_shared_tenancy,
    )
    agreement.template = select_template(agreement, terms.get("purpose", "RESIDENTIAL"))
    version = AgreementVersion.objects.create(agreement=agreement, version_number=1, created_by=actor,
                                              change_summary="Initial draft")
    AgreementTerms.objects.create(version=version, **{k: v for k, v in terms.items() if k in TERM_FIELDS})
    agreement.current_version = version
    agreement.save()
    AgreementParty.objects.create(agreement=agreement, user=landlord, role="LANDLORD", display_name=landlord.full_name,
                                  status="ACCEPTED", joined_at=timezone.now())
    audit.record("agreement.created", actor=actor, target=agreement, request=request,
                 metadata={"unit": str(unit.pk), "dealer": bool(dealer), "renewal": bool(renewal_of)})
    notify_many([landlord, dealer], "agreement_created", {"reference": agreement.reference},
                link=f"/agreements/{agreement.pk}/")
    return agreement


def _editable_version(agreement):
    version = agreement.current_version
    if agreement.status not in EDITABLE_STATUSES or version is None or version.status != "DRAFT":
        raise TransitionError(_("Only draft agreements can be edited. Start a revision to change agreed terms."))
    return version


@transaction.atomic
def update_terms(actor, agreement, terms, request=None):
    agreement = lock_agreement(agreement)
    relation_or_403(actor, agreement, {"landlord", "dealer"})
    version = _editable_version(agreement)
    current = {f: getattr(version.terms, f) for f in TERM_FIELDS}
    current.update({k: v for k, v in terms.items() if k in TERM_FIELDS})
    _validate_terms(current)
    _check_unit_conflict(agreement.unit, current["start_date"], current["end_date"], exclude_agreement=agreement,
                         renewal_of=agreement.renewal_of)
    AgreementTerms.objects.filter(version=version).update(**current, updated_at=timezone.now())
    agreement.start_date, agreement.end_date = current["start_date"], current["end_date"]
    agreement.template = select_template(agreement, current["purpose"]) or agreement.template
    agreement.save()
    audit.record("agreement.terms_updated", actor=actor, target=agreement, request=request,
                 metadata={"version": version.version_number})
    return agreement


@transaction.atomic
def start_revision(actor, agreement, summary="", request=None):
    """Create a new draft version from the current locked one. Consent on the old version becomes invalid."""
    from apps.consents.services import invalidate_consents

    agreement = lock_agreement(agreement)
    relation_or_403(actor, agreement, {"landlord", "dealer"})
    old = agreement.current_version
    if old.status == "DRAFT" and agreement.status in EDITABLE_STATUSES:
        return agreement  # already editable
    if agreement.status not in REVISABLE_STATUSES:
        raise TransitionError(_("This agreement can no longer be revised."))
    new = AgreementVersion.objects.create(agreement=agreement, version_number=old.version_number + 1,
                                          previous_version=old, created_by=actor,
                                          change_summary=(summary or "Revision")[:255])
    AgreementTerms.objects.create(version=new, **{f: getattr(old.terms, f) for f in TERM_FIELDS})
    AgreementVersion.objects.filter(pk=old.pk).update(status="SUPERSEDED", superseded_at=timezone.now())
    invalidate_consents(old, reason=f"Superseded by version {new.version_number}")
    agreement.parties.update(reviewed_version=None)
    agreement.current_version = new
    _transition(agreement, S.DRAFT, actor=actor, reason=summary or "Revision started", request=request,
                action="revision_started")
    audit.record("agreement.version_created", actor=actor, target=agreement, request=request,
                 metadata={"version": new.version_number, "previous": old.version_number})
    notify_many([p.user for p in signatory_parties(agreement) if p.user_id and p.user_id != actor.pk],
                "consent_invalidated", {"reference": agreement.reference, "version": new.version_number},
                link=f"/agreements/{agreement.pk}/", level="action")
    return agreement


# ---------------------------------------------------------------- parties, invitations, witnesses
def _hash_token(token):
    return hashlib.sha256(token.encode()).hexdigest()


@transaction.atomic
def invite_tenant(actor, agreement, *, email, full_name, role="TENANT", request=None):
    from apps.accounts.models import User

    agreement = lock_agreement(agreement)
    relation_or_403(actor, agreement, {"landlord", "dealer"})
    _editable_version(agreement)
    email = email.strip().lower()
    if role not in ("TENANT", "CO_TENANT"):
        raise DomainError(_("Invalid party role."))
    if email == agreement.landlord.email:
        raise DomainError(_("The landlord cannot also be the tenant."))
    existing_user = User.objects.filter(email=email).first()
    if agreement.parties.exclude(status__in=["REMOVED", "REJECTED"]).filter(
            Q(invitations__email=email) | Q(user__email=email)).exists():
        raise DomainError(_("This person is already a party to the agreement."))
    party = AgreementParty.objects.create(agreement=agreement, role=role, display_name=full_name.strip()[:150],
                                          status="INVITED")
    token = secrets.token_urlsafe(32)
    AgreementInvitation.objects.create(agreement=agreement, party=party, email=email, token_hash=_hash_token(token),
                                       invited_by=actor,
                                       expires_at=timezone.now() + timedelta(days=settings.INVITATION_TTL_DAYS))
    link = f"{settings.SITE_URL}/agreements/invitations/{token}/"
    transaction.on_commit(lambda: send_plain_email(
        email, "PakRent Verify: rental agreement invitation",
        f"{actor.full_name} invited you to review rental agreement {agreement.reference} on PakRent Verify.\n"
        f"Open the secure link (valid {settings.INVITATION_TTL_DAYS} days):\n{link}\n\n"
        "Sign in or create an account with this email address to continue."))
    if existing_user:
        notify(existing_user, "tenant_invitation", {"inviter": actor.full_name, "reference": agreement.reference},
               link=f"/agreements/invitations/{token}/", level="action")
    audit.record("agreement.tenant_invited", actor=actor, target=agreement, request=request,
                 metadata={"party": str(party.pk), "role": role})
    return party, token


def _get_invitation(token):
    inv = (AgreementInvitation.objects.select_for_update().select_related("agreement", "party")
           .filter(token_hash=_hash_token(token or "")).first())
    if inv is None:
        raise DomainError(_("This invitation link is invalid."), code="invitation_invalid")
    if inv.status == "PENDING" and inv.expires_at <= timezone.now():
        inv.status = "EXPIRED"
        inv.save(update_fields=["status"])
    if inv.status != "PENDING":
        raise DomainError(_("This invitation is no longer available (%(s)s).") % {"s": inv.get_status_display()},
                          code="invitation_closed")
    return inv


def peek_invitation(token):
    inv = AgreementInvitation.objects.select_related("agreement", "agreement__property", "invited_by").filter(
        token_hash=_hash_token(token or "")).first()
    return inv


@transaction.atomic
def accept_invitation(user, token, request=None):
    from apps.accounts.services import request_role

    inv = _get_invitation(token)
    if inv.email.lower() != user.email.lower():
        raise AuthorizationError(_("This invitation was sent to a different email address."))
    if inv.agreement.landlord_id == user.pk:
        raise DomainError(_("The landlord cannot accept a tenant invitation."))
    if not user.has_role(RoleCode.TENANT):
        request_role(user, RoleCode.TENANT, request=request)
    agreement = lock_agreement(inv.agreement)
    party = inv.party
    party.user, party.status, party.joined_at = user, "ACCEPTED", timezone.now()
    try:
        with transaction.atomic():
            party.save()
    except IntegrityError as exc:
        raise DomainError(_("You are already a party to this agreement.")) from exc
    inv.status, inv.responded_at, inv.responded_by = "ACCEPTED", timezone.now(), user
    inv.save()
    audit.record("agreement.invitation_accepted", actor=user, target=agreement, request=request)
    if agreement.status == S.INVITATION_SENT and not active_tenant_parties(agreement).filter(status="INVITED").exists():
        _transition(agreement, S.AWAITING_TENANT_REVIEW, actor=user, reason="All tenants joined", request=request)
    notify_many([agreement.landlord, agreement.prepared_by_dealer], "agreement_review",
                {"reference": agreement.reference, "version": agreement.current_version.version_number},
                link=f"/agreements/{agreement.pk}/")
    return agreement


@transaction.atomic
def reject_invitation(user, token, note="", request=None):
    inv = _get_invitation(token)
    if inv.email.lower() != user.email.lower():
        raise AuthorizationError(_("This invitation was sent to a different email address."))
    agreement = lock_agreement(inv.agreement)
    inv.status, inv.responded_at, inv.responded_by, inv.response_note = "REJECTED", timezone.now(), user, note[:255]
    inv.save()
    AgreementParty.objects.filter(pk=inv.party_id).update(status="REJECTED", user=user)
    audit.record("agreement.invitation_rejected", actor=user, target=agreement, request=request)
    if agreement.status in (S.INVITATION_SENT, S.AWAITING_TENANT_REVIEW):
        _transition(agreement, S.CORRECTION_REQUESTED, actor=user, reason="Tenant declined the invitation",
                    request=request)
    notify_many([agreement.landlord, agreement.prepared_by_dealer], "correction_requested",
                {"reference": agreement.reference}, link=f"/agreements/{agreement.pk}/", level="action")
    return agreement


@transaction.atomic
def remove_party(actor, agreement, party, request=None):
    agreement = lock_agreement(agreement)
    relation_or_403(actor, agreement, {"landlord", "dealer"})
    _editable_version(agreement)
    if party.agreement_id != agreement.pk or party.role == "LANDLORD":
        raise DomainError(_("This party cannot be removed."))
    AgreementParty.objects.filter(pk=party.pk).update(status="REMOVED")
    AgreementInvitation.objects.filter(party=party, status="PENDING").update(status="REVOKED")
    audit.record("agreement.party_removed", actor=actor, target=agreement, request=request)


@transaction.atomic
def add_witness(actor, agreement, *, kind, full_name, relationship="", identity_number="", mobile="", age=None,
                notice_acknowledged=False, request=None):
    agreement = lock_agreement(agreement)
    relation_or_403(actor, agreement, {"landlord", "dealer"})
    _editable_version(agreement)
    if not notice_acknowledged:
        raise DomainError(_("Confirm that this person has been informed that their details will be shared."))
    if kind not in Witness.Kind.values:
        raise DomainError(_("Invalid type."))
    cnic = normalize_cnic(identity_number) if identity_number else ""
    if kind == "REFERENCE" and not cnic:
        raise DomainError(_("References require a CNIC number."))
    mobile_norm = ""
    if mobile:
        from apps.core.validators import normalize_pk_mobile

        mobile_norm = normalize_pk_mobile(mobile)
    w = Witness.objects.create(agreement=agreement, kind=kind, full_name=full_name.strip()[:150],
                               relationship=relationship[:60], identity_number_encrypted=cnic,
                               identity_last_digit=cnic[-1:] if cnic else "", mobile_encrypted=mobile_norm, age=age,
                               notice_acknowledged=True, added_by=actor)
    audit.record("agreement.witness_added", actor=actor, target=agreement, request=request, metadata={"kind": kind})
    return w


@transaction.atomic
def remove_witness(actor, agreement, witness, request=None):
    agreement = lock_agreement(agreement)
    relation_or_403(actor, agreement, {"landlord", "dealer"})
    _editable_version(agreement)
    Witness.objects.filter(pk=witness.pk, agreement=agreement).delete()
    audit.record("agreement.witness_removed", actor=actor, target=agreement, request=request)


# ---------------------------------------------------------------- content & locking
def build_content(agreement, version):
    t = version.terms
    prop, unit = agreement.property, agreement.unit
    parties = []
    for p in signatory_parties(agreement).select_related("user"):
        info = {"role": p.role, "name": p.user.full_name if p.user_id else p.display_name,
                "user_id": str(p.user_id or ""), "party_id": str(p.pk)}
        info.update(identity_summary(p.user))
        parties.append(info)
    witnesses = [{"kind": w.kind, "name": w.full_name, "relationship": w.relationship, "age": w.age,
                  "masked_id": mask_cnic("00000-0000000-" + w.identity_last_digit) if w.identity_last_digit else "",
                  "id_binding": keyed_hash(w.identity_number_encrypted, "witness")[:16]
                  if w.identity_number_encrypted else ""}
                 for w in agreement.witnesses.order_by("kind", "created_at")]
    template = agreement.template
    return {
        "schema": "pakrent.agreement/1",
        "agreement_reference": agreement.reference,
        "agreement_id": str(agreement.pk),
        "version_number": version.version_number,
        "language": agreement.language,
        "template": {"code": template.code, "version": template.version} if template else None,
        "renewal_of": agreement.renewal_of.reference if agreement.renewal_of_id else None,
        "property": {"reference": prop.reference, "title": prop.title, "category": prop.category,
                     "unit": unit.label, "address": prop.complete_address, "area": prop.area, "city": prop.city,
                     "tehsil": prop.tehsil.name, "district": prop.district.name, "province": prop.province.name,
                     "police_station": prop.police_station.name if prop.police_station_id else ""},
        "parties": parties,
        "witnesses": witnesses,
        "terms": {f: (str(getattr(t, f)) if getattr(t, f) is not None else None) for f in TERM_FIELDS}
        | {"duration_months": t.duration_months},
        "policy": {"name": agreement.policy.name, "version": agreement.policy.version} if agreement.policy_id else None,
    }


def _lock_version(version, agreement):
    content = build_content(agreement, version)
    version.content = content
    version.content_hash = canonical_hash(content)
    version.locked_at = timezone.now()
    version.status = "LOCKED"
    version.save()
    return version


@transaction.atomic
def send_for_review(actor, agreement, request=None):
    agreement = lock_agreement(agreement)
    relation_or_403(actor, agreement, {"landlord", "dealer"})
    version = _editable_version(agreement)
    if agreement.status != S.DRAFT:
        raise TransitionError(_("Start a revision before sending the agreement again."))
    tenants = active_tenant_parties(agreement)
    if not tenants.exists():
        raise DomainError(_("Invite at least one tenant first."))
    policy = agreement.policy
    if policy and policy.references_required:
        refs = agreement.witnesses.filter(kind="REFERENCE").count()
        if refs < policy.references_required:
            raise DomainError(_("This jurisdiction requires %(n)s references with CNIC details.") %
                              {"n": policy.references_required}, code="references_required")
    _lock_version(version, agreement)
    target = S.INVITATION_SENT if tenants.filter(status="INVITED").exists() else S.AWAITING_TENANT_REVIEW
    _transition(agreement, target, actor=actor, reason=f"Version {version.version_number} sent for review",
                request=request, action="sent_for_review")
    audit.record("agreement.version_locked", actor=actor, target=agreement, request=request,
                 metadata={"version": version.version_number, "hash": version.content_hash})
    notify_many([p.user for p in tenants if p.user_id], "agreement_review",
                {"reference": agreement.reference, "version": version.version_number},
                link=f"/agreements/{agreement.pk}/", level="action",
                dedupe_key=f"review:{version.pk}")
    return agreement


@transaction.atomic
def accept_terms(user, agreement, request=None):
    """A tenant accepts the proposed terms of the current version (step before formal consent)."""
    agreement = lock_agreement(agreement)
    party = party_for(user, agreement)
    if party is None or not party.is_tenant_side or party.status != "ACCEPTED":
        raise AuthorizationError(_("Only a tenant party can accept the proposed terms."))
    if agreement.status != S.AWAITING_TENANT_REVIEW:
        raise TransitionError(_("The agreement is not awaiting tenant review."))
    party.reviewed_version = agreement.current_version
    party.save(update_fields=["reviewed_version", "updated_at"])
    audit.record("agreement.terms_accepted", actor=user, target=agreement, request=request,
                 metadata={"version": agreement.current_version.version_number})
    pending = active_tenant_parties(agreement).exclude(reviewed_version=agreement.current_version)
    if not pending.exists():
        _transition(agreement, S.AWAITING_PARTY_CONSENT, actor=user, reason="Tenants accepted the terms",
                    request=request)
        notify_many([p.user for p in signatory_parties(agreement) if p.user_id], "agreement_review",
                    {"reference": agreement.reference, "version": agreement.current_version.version_number},
                    link=f"/agreements/{agreement.pk}/consent/", level="action",
                    dedupe_key=f"consent-ready:{agreement.current_version_id}")
    return agreement


@transaction.atomic
def request_correction(user, agreement, note, request=None):
    agreement = lock_agreement(agreement)
    if not (note or "").strip():
        raise DomainError(_("Describe the correction you need."))
    party = party_for(user, agreement)
    if party is None or party.status != "ACCEPTED":
        raise AuthorizationError(_("Only agreement parties can request corrections."))
    if agreement.status not in (S.INVITATION_SENT, S.AWAITING_TENANT_REVIEW, S.AWAITING_PARTY_CONSENT):
        raise TransitionError(_("Corrections cannot be requested at this stage."))
    _transition(agreement, S.CORRECTION_REQUESTED, actor=user, reason=note, request=request,
                action="correction_requested")
    notify_many([agreement.landlord, agreement.prepared_by_dealer] + [p.user for p in signatory_parties(agreement)
                                                                       if p.user_id and p.user_id != user.pk],
                "correction_requested", {"reference": agreement.reference}, link=f"/agreements/{agreement.pk}/",
                level="action")
    return agreement


def after_consent(agreement, actor, request=None):
    """Called by the consent service inside its transaction."""
    version = agreement.current_version
    needed = list(signatory_parties(agreement))
    if any(p.status != "ACCEPTED" or p.user_id is None for p in needed):
        return agreement
    consented = set(version.consents.filter(is_valid=True).values_list("party_id", flat=True))
    if all(p.pk in consented for p in needed):
        _transition(agreement, S.PARTIES_CONFIRMED, actor=actor, reason="All parties confirmed the same version",
                    request=request)
    return agreement


# ---------------------------------------------------------------- submission and routing
def _parties_identity_ready(agreement):
    for p in signatory_parties(agreement).select_related("user"):
        ident = getattr(p.user, "identity", None)
        if ident is None or ident.status not in POSITIVE_VERIFICATION_STATUSES:
            return p
    return None


@transaction.atomic
def submit_application(actor, agreement, request=None):
    from apps.registrations.services import forward_to_police
    from apps.verification.legal import open_legal_review

    agreement = lock_agreement(agreement)
    relation_or_403(actor, agreement, {"landlord", "dealer"})
    if agreement.status != S.PARTIES_CONFIRMED:
        if agreement.submitted_at and agreement.status in (S.LEGAL_REVIEW_PENDING, S.REGISTRATION_PENDING):
            raise DomainError(_("This application has already been submitted."), code="duplicate_submission")
        raise TransitionError(_("Both parties must confirm the agreement before submission."))
    missing = _parties_identity_ready(agreement)
    if missing is not None:
        raise DomainError(_("Identity verification is incomplete for %(name)s.") % {"name": missing.display_name},
                          code="identity_incomplete")
    if agreement.property.verification_status not in POSITIVE_VERIFICATION_STATUSES:
        raise DomainError(_("The property's ownership evidence must be reviewed before submission."),
                          code="property_unverified")
    policy = agreement.policy
    required = set(policy.required_documents if policy else [])
    present = set(agreement.documents.filter(is_current=True, scan_status="CLEAN").values_list("category", flat=True))
    if required - present:
        raise DomainError(_("Required supporting documents are missing: %(d)s") % {"d": ", ".join(sorted(required - present))},
                          code="documents_missing")
    agreement.submitted_at = timezone.now()
    if policy is None or policy.legal_review_required:
        agreement.legal_status = VS.PENDING
        _transition(agreement, S.LEGAL_REVIEW_PENDING, actor=actor, reason="Submitted for legal review",
                    request=request, action="submitted")
        open_legal_review(agreement, actor, request=request)
    elif policy.police_registration_required:
        _transition(agreement, S.REGISTRATION_PENDING, actor=actor, reason="Submitted for registration",
                    request=request, action="submitted")
        forward_to_police(agreement, actor, request=request)
    else:
        _transition(agreement, S.READY_FOR_ACTIVATION, actor=actor, reason="No further review required",
                    request=request, action="submitted")
        finalize_and_maybe_activate(agreement, actor, request=request)
    return agreement


def finalize_and_maybe_activate(agreement, actor, request=None):
    from apps.documents.generation import finalize_agreement_documents

    finalize_agreement_documents(agreement, actor, request=request)
    if agreement.start_date and agreement.start_date <= timezone.localdate():
        activate_agreement(agreement, actor, request=request, system=True)


@transaction.atomic
def activate_agreement(agreement, actor=None, request=None, system=False):
    """READY_FOR_ACTIVATION -> ACTIVE. Locks the unit row and relies on the partial unique index to make
    concurrent activations of conflicting exclusive tenancies impossible."""
    from apps.payments.services import generate_schedule
    from apps.properties.models import PropertyUnit

    agreement = lock_agreement(agreement)
    if not system:
        relation_or_403(actor, agreement, {"landlord", "dealer"})
    if agreement.status != S.READY_FOR_ACTIVATION:
        raise TransitionError(_("Only agreements ready for activation can be activated."))
    unit = PropertyUnit.objects.select_for_update().get(pk=agreement.unit_id)
    if agreement.renewal_of_id:
        previous = lock_agreement(agreement.renewal_of)
        if previous.status in OCCUPYING_STATUSES:
            _transition(previous, S.EXPIRED, actor=actor, reason=f"Renewed by {agreement.reference}",
                        request=request, action="renewed")
        previous.renewal_requests.filter(status="ACCEPTED", renewal_agreement=agreement).update(status="COMPLETED")
    _check_unit_conflict(unit, agreement.start_date, agreement.end_date, exclude_agreement=agreement)
    try:
        with transaction.atomic():
            agreement.activated_at = timezone.now()
            _transition(agreement, S.ACTIVE, actor=actor, reason="Activated", request=request, action="activated")
    except IntegrityError as exc:
        raise DomainError(_("This unit already has an active exclusive tenancy."), code="unit_conflict") from exc
    unit.occupancy = "OCCUPIED"
    unit.save(update_fields=["occupancy", "updated_at"])
    generate_schedule(agreement)
    notify_many(stakeholders(agreement), "agreement_activated", {"reference": agreement.reference},
                link=f"/agreements/{agreement.pk}/", dedupe_key=f"activated:{agreement.pk}")
    return agreement


@transaction.atomic
def cancel_agreement(actor, agreement, reason="", request=None):
    agreement = lock_agreement(agreement)
    relation_or_403(actor, agreement, {"landlord", "dealer"})
    if agreement.status in (S.LEGAL_REVIEW_PENDING, S.REGISTRATION_PENDING):
        raise TransitionError(_("Applications under official review cannot be cancelled here."))
    _transition(agreement, S.CANCELLED, actor=actor, reason=reason or "Cancelled", request=request, action="cancelled")
    AgreementInvitation.objects.filter(agreement=agreement, status="PENDING").update(status="REVOKED")
    if agreement.renewal_of_id:
        agreement.renewal_of.renewal_requests.filter(renewal_agreement=agreement, status="ACCEPTED").update(
            status="CANCELLED")
        prev = lock_agreement(agreement.renewal_of)
        if prev.status == S.RENEWAL_REQUESTED:
            _transition(prev, S.ACTIVE, actor=actor, reason="Renewal cancelled", request=request)
    return agreement


def mark_version_viewed(user, agreement):
    from apps.consents.models import VersionViewRecord

    version = agreement.current_version
    if version and version.status == "LOCKED" and party_for(user, agreement):
        VersionViewRecord.objects.get_or_create(user=user, version=version)
