"""Police registration routing and officer decisions (simulated unless an authorised provider is configured)."""
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.accounts.roles import RoleCode
from apps.agreements.models import AgreementStatus as S
from apps.agreements.services import _transition, finalize_and_maybe_activate, lock_agreement, stakeholders
from apps.audit import services as audit
from apps.core.exceptions import AuthorizationError, DomainError, TransitionError
from apps.core.models import VerificationStatus as VS
from apps.jurisdictions.models import OfficerAssignment
from apps.jurisdictions.services import station_ids_for
from apps.notifications.services import notify_many
from apps.verification.models import VerificationDecision
from apps.verification.services import OPEN, D, validate_decision
from integrations.police.providers import ProviderNotAvailable, get_police_provider

from .models import PoliceRegistrationRequest


def forward_to_police(agreement, actor, request=None):
    if agreement.police_station_id is None:
        agreement.police_station = agreement.property.police_station
        if agreement.police_station_id is None:
            raise DomainError(_("No police station is mapped for this property. The district administrator must "
                                "correct the jurisdiction first."), code="jurisdiction_unresolved")
        agreement.save(update_fields=["police_station", "updated_at"])
    provider = get_police_provider()
    days = agreement.policy.registration_deadline_days if agreement.policy_id else 7
    req = PoliceRegistrationRequest.objects.create(
        agreement=agreement, version=agreement.current_version, police_station=agreement.police_station,
        provider=provider.code, is_simulated=provider.is_simulated,
        deadline_at=(agreement.submitted_at or timezone.now()) + timedelta(days=days))
    try:
        provider.submit(req)
    except ProviderNotAvailable as exc:
        raise DomainError(str(exc)) from exc
    agreement.registration_status = VS.PENDING
    agreement.save(update_fields=["registration_status", "updated_at"])
    audit.record("registration.submitted", actor=actor, target=agreement, request=request,
                 metadata={"station": str(agreement.police_station_id), "provider": provider.code,
                           "simulated": provider.is_simulated})
    officers = [a.user for a in OfficerAssignment.active().filter(kind="POLICE_OFFICER",
                                                                   police_station=agreement.police_station)
                .select_related("user")]
    notify_many(officers, "police_new_application", {"reference": agreement.reference},
                link=f"/review/registrations/{req.pk}/", level="action", dedupe_key=f"police-new:{req.pk}")
    return req


def registration_queryset(officer):
    return PoliceRegistrationRequest.objects.filter(police_station_id__in=station_ids_for(officer))


@transaction.atomic
def decide_registration(officer, req, decision, *, reason="", official_reference="", request=None):
    from apps.documents.generation import generate_registration_ack

    req = PoliceRegistrationRequest.objects.select_for_update().get(pk=req.pk)
    validate_decision(decision, reason)
    if not officer.has_role(RoleCode.POLICE_OFFICER) or req.police_station_id not in station_ids_for(officer):
        audit.record("registration.decision", actor=officer, target=req.agreement, outcome="DENIED", request=request)
        raise AuthorizationError(_("This application is outside your authorised jurisdiction."))
    if req.assigned_officer_id and req.assigned_officer_id != officer.pk and decision != D.START_REVIEW:
        raise AuthorizationError(_("Another officer is reviewing this application."))
    agreement = lock_agreement(req.agreement)
    if req.status not in OPEN or agreement.status != S.REGISTRATION_PENDING:
        raise TransitionError(_("This registration application is already closed."))
    if req.version_id != agreement.current_version_id:
        raise TransitionError(_("The agreement version changed; this application is stale."))
    provider = get_police_provider(req.provider)
    reference = ""
    if decision == D.APPROVE:
        try:
            outcome = provider.approval_outcome(req, officer, official_reference)
        except ProviderNotAvailable as exc:
            raise DomainError(str(exc), code="official_not_allowed") from exc
        status, reference, simulated = outcome.status, outcome.reference, outcome.is_simulated
        req.is_simulated = simulated
    else:
        if official_reference:
            raise DomainError(_("A registration reference can only be recorded with an approval."))
        status = {D.START_REVIEW: VS.UNDER_REVIEW, D.REJECT: VS.REJECTED,
                  D.REQUEST_CORRECTION: VS.ADDITIONAL_INFORMATION_REQUIRED}[decision]
    req.status = status
    req.assigned_officer = officer
    if decision != D.START_REVIEW:
        req.decided_at = timezone.now()
    if reference:
        req.registration_reference = reference
    req.save()
    VerificationDecision.objects.create(kind="POLICE", decision=decision, resulting_status=status, decided_by=officer,
                                        reason=reason, reference_number=reference, is_simulated=req.is_simulated,
                                        agreement_version=req.version, police_request=req)
    agreement.registration_status = status if decision != D.START_REVIEW else VS.UNDER_REVIEW
    agreement.save(update_fields=["registration_status", "updated_at"])
    audit.record(f"registration.decision.{decision.lower()}", actor=officer, target=agreement, request=request,
                 metadata={"status": status, "simulated": req.is_simulated})
    if decision == D.START_REVIEW:
        return req
    if decision in (D.REJECT, D.REQUEST_CORRECTION):
        _transition(agreement, S.CORRECTION_REQUESTED, actor=officer, reason=f"Registration: {reason}",
                    request=request, action="registration_returned")
    else:
        _transition(agreement, S.READY_FOR_ACTIVATION, actor=officer, reason="Registration decision recorded",
                    request=request, action="registration_recorded")
        generate_registration_ack(agreement, req, officer, request=request)
        finalize_and_maybe_activate(agreement, officer, request=request)
    notify_many(stakeholders(agreement), "police_registration",
                {"reference": agreement.reference, "status": VS(status).label}, link=f"/agreements/{agreement.pk}/")
    return req
