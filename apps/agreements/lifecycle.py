"""Renewal and termination of active agreements. History is never overwritten: a renewal is a new linked
agreement with its own versions, consents and reviews; a termination is a request with its own record."""
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.audit import services as audit
from apps.core.exceptions import AuthorizationError, DomainError, TransitionError
from apps.notifications.services import notify_many

from .models import OCCUPYING_STATUSES, AgreementParty, Witness, AgreementStatus as S, RenewalRequest, TerminationRequest
from .services import TERM_FIELDS, _transition, create_agreement, lock_agreement, party_for, stakeholders


def _other_parties(agreement, user):
    return [p.user for p in agreement.parties.select_related("user") if p.user_id and p.user_id != user.pk
            and p.status == "ACCEPTED"]


def _require_party(user, agreement):
    party = party_for(user, agreement)
    if party is None or party.status != "ACCEPTED":
        raise AuthorizationError(_("Only agreement parties can do this."))
    return party


# ---------------------------------------------------------------- renewal
@transaction.atomic
def request_renewal(user, agreement, *, proposed_end_date, proposed_monthly_rent, notes="", request=None):
    agreement = lock_agreement(agreement)
    _require_party(user, agreement)
    if agreement.status != S.ACTIVE:
        raise TransitionError(_("Only active agreements can be renewed."))
    if proposed_end_date <= agreement.end_date:
        raise DomainError(_("The new end date must be after the current end date."))
    if Decimal(str(proposed_monthly_rent)) <= 0:
        raise DomainError(_("Monthly rent must be greater than zero."))
    rr = RenewalRequest.objects.create(agreement=agreement, requested_by=user, proposed_end_date=proposed_end_date,
                                       proposed_monthly_rent=proposed_monthly_rent, notes=notes[:1000])
    _transition(agreement, S.RENEWAL_REQUESTED, actor=user, reason="Renewal requested", request=request,
                action="renewal_requested")
    notify_many(_other_parties(agreement, user), "renewal_request", {"reference": agreement.reference},
                link=f"/agreements/{agreement.pk}/", level="action")
    return rr


@transaction.atomic
def respond_renewal(user, rr, accept, note="", request=None):
    rr = RenewalRequest.objects.select_for_update().get(pk=rr.pk)
    agreement = lock_agreement(rr.agreement)
    _require_party(user, agreement)
    if rr.status != "PENDING":
        raise TransitionError(_("This renewal request is closed."))
    requester_is_landlord = rr.requested_by_id == agreement.landlord_id
    responder_is_landlord = user.pk == agreement.landlord_id
    if user.pk == rr.requested_by_id or requester_is_landlord == responder_is_landlord:
        raise AuthorizationError(_("The other side of the agreement must respond to this renewal request."))
    rr.responded_by, rr.responded_at = user, timezone.now()
    if not accept:
        rr.status = "REJECTED"
        rr.save()
        _transition(agreement, S.ACTIVE, actor=user, reason=f"Renewal declined: {note}"[:255], request=request)
        notify_many([rr.requested_by], "renewal_request", {"reference": agreement.reference},
                    link=f"/agreements/{agreement.pk}/")
        return rr
    old_terms = agreement.current_version.terms
    terms = {f: getattr(old_terms, f) for f in TERM_FIELDS}
    terms.update(start_date=agreement.end_date + timedelta(days=1), end_date=rr.proposed_end_date,
                 possession_date=None, monthly_rent=rr.proposed_monthly_rent)
    renewal = create_agreement(agreement.landlord, unit=agreement.unit, terms=terms, landlord=agreement.landlord,
                               language=agreement.language, renewal_of=agreement, request=request)
    if agreement.prepared_by_dealer_id:
        renewal.prepared_by_dealer = agreement.prepared_by_dealer
        renewal.save(update_fields=["prepared_by_dealer"])
    for p in agreement.parties.filter(status="ACCEPTED").exclude(role="LANDLORD"):
        AgreementParty.objects.create(agreement=renewal, user=p.user, role=p.role, display_name=p.display_name,
                                      status="ACCEPTED", joined_at=timezone.now())
    for w in agreement.witnesses.all():
        Witness.objects.create(agreement=renewal, kind=w.kind, full_name=w.full_name, relationship=w.relationship,
                               identity_number_encrypted=w.identity_number_encrypted,
                               identity_last_digit=w.identity_last_digit, mobile_encrypted=w.mobile_encrypted,
                               age=w.age, notice_acknowledged=True, added_by=user)
    rr.status, rr.renewal_agreement = "ACCEPTED", renewal
    rr.save()
    audit.record("agreement.renewal_accepted", actor=user, target=agreement, request=request,
                 metadata={"renewal": renewal.reference})
    notify_many(stakeholders(agreement), "renewal_request", {"reference": agreement.reference},
                link=f"/agreements/{renewal.pk}/")
    return rr


@transaction.atomic
def cancel_renewal(user, rr, request=None):
    rr = RenewalRequest.objects.select_for_update().get(pk=rr.pk)
    if rr.requested_by_id != user.pk or rr.status != "PENDING":
        raise AuthorizationError(_("Only the requester can cancel a pending renewal request."))
    rr.status = "CANCELLED"
    rr.save()
    agreement = lock_agreement(rr.agreement)
    if agreement.status == S.RENEWAL_REQUESTED:
        _transition(agreement, S.ACTIVE, actor=user, reason="Renewal request cancelled", request=request)
    return rr


# ---------------------------------------------------------------- termination
@transaction.atomic
def request_termination(user, agreement, *, reason, intended_vacation_date, notice_date=None, request=None):
    agreement = lock_agreement(agreement)
    _require_party(user, agreement)
    if agreement.status not in (S.ACTIVE, S.RENEWAL_REQUESTED):
        raise TransitionError(_("Only active agreements can be terminated."))
    if not (reason or "").strip():
        raise DomainError(_("A reason is required."))
    notice_date = notice_date or timezone.localdate()
    if intended_vacation_date < notice_date:
        raise DomainError(_("The vacation date cannot be before the notice date."))
    if agreement.status == S.RENEWAL_REQUESTED:
        agreement.renewal_requests.filter(status="PENDING").update(status="CANCELLED")
    tr = TerminationRequest.objects.create(agreement=agreement, requested_by=user, reason=reason.strip(),
                                           notice_date=notice_date, intended_vacation_date=intended_vacation_date)
    _transition(agreement, S.TERMINATION_REQUESTED, actor=user, reason="Termination requested", request=request,
                action="termination_requested")
    notify_many(_other_parties(agreement, user), "termination_request", {"reference": agreement.reference},
                link=f"/agreements/{agreement.pk}/", level="action")
    return tr


@transaction.atomic
def respond_termination(user, tr, agree, note="", request=None):
    tr = TerminationRequest.objects.select_for_update().get(pk=tr.pk)
    agreement = tr.agreement
    _require_party(user, agreement)
    if user.pk == tr.requested_by_id:
        raise AuthorizationError(_("The other party must acknowledge the termination request."))
    if tr.status != "PENDING":
        raise TransitionError(_("This termination request has already been answered."))
    tr.status = "MUTUAL" if agree else "DISPUTED"
    tr.acknowledged_by, tr.acknowledged_at, tr.response_note = user, timezone.now(), note[:500]
    tr.save()
    audit.record("termination.mutual" if agree else "termination.disputed", actor=user, target=agreement,
                 request=request)
    notify_many(stakeholders(agreement), "termination_update",
                {"reference": agreement.reference, "status": tr.get_status_display()},
                link=f"/agreements/{agreement.pk}/")
    return tr


def complete_termination_internal(tr, actor, request=None):
    from apps.documents.generation import generate_termination_ack

    agreement = lock_agreement(tr.agreement)
    tr.status, tr.completed_at = "COMPLETED", timezone.now()
    tr.save()
    _transition(agreement, S.TERMINATED, actor=actor, reason="Termination completed", request=request,
                action="terminated")
    unit = agreement.unit
    if not unit.agreements.filter(status__in=OCCUPYING_STATUSES).exclude(pk=agreement.pk).exists():
        unit.occupancy = "AVAILABLE"
        unit.save(update_fields=["occupancy", "updated_at"])
    generate_termination_ack(agreement, tr, actor, request=request)
    notify_many(stakeholders(agreement), "termination_update",
                {"reference": agreement.reference, "status": tr.get_status_display()},
                link=f"/agreements/{agreement.pk}/")
    return tr


def cancel_termination_internal(tr, actor, reason="", request=None):
    tr.status = "CANCELLED"
    tr.save()
    agreement = lock_agreement(tr.agreement)
    if agreement.status == S.TERMINATION_REQUESTED:
        _transition(agreement, S.ACTIVE, actor=actor, reason=reason or "Termination request cancelled",
                    request=request)
    return tr


@transaction.atomic
def complete_termination(user, tr, request=None):
    """Landlord confirms possession was returned for a mutually agreed termination."""
    tr = TerminationRequest.objects.select_for_update().get(pk=tr.pk)
    if tr.agreement.landlord_id != user.pk:
        raise AuthorizationError(_("Only the landlord can confirm that the property was vacated."))
    if tr.status != "MUTUAL":
        raise TransitionError(_("Only mutually agreed terminations can be completed. Disputed requests need a "
                                "legal decision."))
    return complete_termination_internal(tr, user, request=request)


@transaction.atomic
def cancel_termination(user, tr, request=None):
    tr = TerminationRequest.objects.select_for_update().get(pk=tr.pk)
    if tr.requested_by_id != user.pk or tr.status not in ("PENDING", "MUTUAL", "DISPUTED"):
        raise AuthorizationError(_("Only the requester can withdraw an open termination request."))
    return cancel_termination_internal(tr, user, request=request)
