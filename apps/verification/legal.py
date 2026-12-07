"""Legal review of submitted agreements by approved legal verification officers.

Recording a decision here is NOT notarisation. Where the policy requires notary attestation (KP Act 2014 s.3(4)),
the reviewer must confirm that a physical/legally valid attestation was obtained and record its reference.
"""
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.accounts.roles import RoleCode
from apps.agreements.models import AgreementStatus as S
from apps.agreements.services import _transition, finalize_and_maybe_activate, lock_agreement, stakeholders
from apps.audit import services as audit
from apps.core.exceptions import AuthorizationError, DomainError, TransitionError
from apps.core.models import VerificationStatus as VS
from apps.notifications.services import notify, notify_many

from .models import LegalVerificationRequest, VerificationDecision
from .services import OPEN, D, decision_to_status, pick_legal_reviewer, validate_decision


def open_legal_review(agreement, actor, request=None):
    party_ids = set(agreement.parties.exclude(user__isnull=True).values_list("user_id", flat=True))
    exclude = party_ids | {agreement.prepared_by_dealer_id} - {None}
    reviewer = pick_legal_reviewer(agreement.property.district, exclude_ids=exclude)
    req = LegalVerificationRequest.objects.create(agreement=agreement, version=agreement.current_version,
                                                  district=agreement.property.district, assigned_officer=reviewer)
    audit.record("legal.submitted", actor=actor, target=agreement, request=request,
                 metadata={"version": agreement.current_version.version_number, "assigned": bool(reviewer)})
    if reviewer:
        notify(reviewer, "legal_assigned", {"reference": agreement.reference}, link=f"/review/legal/{req.pk}/",
               level="action")
    return req


@transaction.atomic
def decide_legal(officer, req, decision, *, reason="", legal_reference="", notary_attested=False, request=None):
    from apps.registrations.services import forward_to_police

    req = LegalVerificationRequest.objects.select_for_update().get(pk=req.pk)
    validate_decision(decision, reason)
    if not officer.has_role(RoleCode.LEGAL_OFFICER):
        raise AuthorizationError(_("Only approved legal verification officers can decide legal reviews."))
    if req.assigned_officer_id != officer.pk:
        raise AuthorizationError(_("This review is not assigned to you."))
    agreement = lock_agreement(req.agreement)
    if officer.pk in set(agreement.parties.values_list("user_id", flat=True)):
        raise AuthorizationError(_("You cannot review an agreement you are party to."))
    if req.status not in OPEN or agreement.status != S.LEGAL_REVIEW_PENDING:
        raise TransitionError(_("This legal review is already closed."))
    if req.version_id != agreement.current_version_id:
        raise TransitionError(_("The agreement version changed; this request is stale."))
    policy = agreement.policy
    if decision == D.APPROVE and policy and policy.notary_attestation_required:
        if not notary_attested or not legal_reference.strip():
            raise DomainError(_("This jurisdiction requires notary attestation. Confirm it was obtained and enter "
                                "the attestation reference."), code="attestation_required")
    status = decision_to_status(decision, VS.MANUALLY_REVIEWED)
    req.status = status
    if decision != D.START_REVIEW:
        req.decided_at = timezone.now()
    if decision == D.APPROVE:
        req.legal_reference = legal_reference.strip()[:80]
        req.notary_attestation_recorded = bool(notary_attested)
    req.save()
    VerificationDecision.objects.create(kind="LEGAL", decision=decision, resulting_status=status, decided_by=officer,
                                        reason=reason, reference_number=req.legal_reference,
                                        agreement_version=req.version, legal_request=req)
    agreement.legal_status = status
    agreement.save(update_fields=["legal_status", "updated_at"])
    audit.record(f"legal.decision.{decision.lower()}", actor=officer, target=agreement, request=request,
                 metadata={"version": req.version.version_number, "status": status})
    if decision == D.START_REVIEW:
        return req
    if decision in (D.REJECT, D.REQUEST_CORRECTION):
        _transition(agreement, S.CORRECTION_REQUESTED, actor=officer, reason=f"Legal review: {reason}",
                    request=request, action="legal_returned")
    elif policy is None or policy.police_registration_required:
        _transition(agreement, S.REGISTRATION_PENDING, actor=officer, reason="Legal review completed",
                    request=request, action="legal_approved")
        forward_to_police(agreement, officer, request=request)
    else:
        _transition(agreement, S.READY_FOR_ACTIVATION, actor=officer, reason="Legal review completed",
                    request=request, action="legal_approved")
        finalize_and_maybe_activate(agreement, officer, request=request)
    notify_many(stakeholders(agreement), "legal_review", {"reference": agreement.reference,
                                                          "status": VS(status).label},
                link=f"/agreements/{agreement.pk}/")
    return req


@transaction.atomic
def decide_disputed_termination(officer, termination, uphold, note, request=None):
    """Record an authorised legal reviewer's decision on a disputed termination request."""
    from apps.agreements.lifecycle import complete_termination_internal, cancel_termination_internal

    if not officer.has_role(RoleCode.LEGAL_OFFICER):
        raise AuthorizationError(_("Only legal officers can decide disputed terminations."))
    from apps.jurisdictions.services import district_ids_for

    agreement = termination.agreement
    if agreement.property.district_id not in district_ids_for(officer, "LEGAL_OFFICER") and \
            not agreement.legal_requests.filter(assigned_officer=officer).exists():
        raise AuthorizationError(_("This agreement is outside your assignment."))
    if officer.pk in set(agreement.parties.values_list("user_id", flat=True)):
        raise AuthorizationError(_("You cannot decide on an agreement you are party to."))
    if termination.status != "DISPUTED":
        raise TransitionError(_("Only disputed terminations need a legal decision."))
    if not (note or "").strip():
        raise DomainError(_("Record the reasons for the decision."))
    termination.legal_decision_note, termination.legal_decided_by = note.strip()[:1500], officer
    termination.save(update_fields=["legal_decision_note", "legal_decided_by", "updated_at"])
    if uphold:
        complete_termination_internal(termination, officer, request=request)
    else:
        cancel_termination_internal(termination, officer, reason="Dismissed by legal decision", request=request)
    return termination
