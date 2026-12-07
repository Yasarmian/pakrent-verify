"""Shared verification helpers + identity/property review decisions."""
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.accounts.models import User
from apps.accounts.roles import RoleCode
from apps.audit import services as audit
from apps.core.exceptions import AuthorizationError, DomainError, TransitionError
from apps.core.models import VerificationStatus as VS
from apps.notifications.services import notify

from .models import VerificationDecision

OPEN = [VS.PENDING, VS.UNDER_REVIEW, VS.ADDITIONAL_INFORMATION_REQUIRED]
D = VerificationDecision.Decision


def approved_users_with_role(code):
    return User.objects.filter(user_roles__role__code=code, user_roles__status="APPROVED", is_active=True,
                               is_suspended=False)


def pick_legal_reviewer(district=None, exclude_ids=()):
    """Least-loaded approved legal officer assigned to the district (falls back to any legal officer)."""
    from apps.jurisdictions.models import OfficerAssignment

    base = approved_users_with_role(RoleCode.LEGAL_OFFICER).exclude(pk__in=list(exclude_ids))
    if district is not None:
        scoped = base.filter(pk__in=OfficerAssignment.active().filter(kind="LEGAL_OFFICER", district=district)
                             .values("user_id"))
        if scoped.exists():
            base = scoped
    return (base.annotate(load=Count("legal_queue", filter=Q(legal_queue__status__in=OPEN), distinct=True)
                          + Count("identity_reviews", filter=Q(identity_reviews__status__in=OPEN), distinct=True)
                          + Count("property_reviews", filter=Q(property_reviews__status__in=OPEN), distinct=True))
            .order_by("load", "date_joined").first())


def decision_to_status(decision, approve_status):
    return {D.START_REVIEW: VS.UNDER_REVIEW, D.APPROVE: approve_status, D.REJECT: VS.REJECTED,
            D.REQUEST_CORRECTION: VS.ADDITIONAL_INFORMATION_REQUIRED}[decision]


def validate_decision(decision, reason):
    if decision not in D.values:
        raise DomainError(_("Unknown decision."))
    if decision in (D.REJECT, D.REQUEST_CORRECTION) and not (reason or "").strip():
        raise DomainError(_("A reason is required for rejections and correction requests."), code="reason_required")


def _assert_reviewer(reviewer, req, subject_user_ids):
    if not reviewer.has_role(RoleCode.LEGAL_OFFICER):
        raise AuthorizationError(_("Only approved legal verification officers can review this."))
    if reviewer.pk in subject_user_ids:
        raise AuthorizationError(_("You cannot review your own records."))
    if req.assigned_reviewer_id and req.assigned_reviewer_id != reviewer.pk:
        raise AuthorizationError(_("This request is assigned to another reviewer."))


@transaction.atomic
def decide_identity(reviewer, req, decision, reason="", request=None):
    from apps.identities.models import IdentityRecord, IdentityVerificationRequest

    req = IdentityVerificationRequest.objects.select_for_update().select_related("identity").get(pk=req.pk)
    validate_decision(decision, reason)
    _assert_reviewer(reviewer, req, {req.identity.user_id})
    if req.status not in OPEN:
        raise TransitionError(_("This request is already closed."))
    if decision != D.START_REVIEW and req.status != VS.UNDER_REVIEW and req.assigned_reviewer_id != reviewer.pk:
        raise TransitionError(_("Start the review before recording a decision."))
    new_status = decision_to_status(decision, VS.MANUALLY_REVIEWED)
    req.status, req.assigned_reviewer = new_status, reviewer
    if decision != D.START_REVIEW:
        req.decided_at = timezone.now()
    req.save()
    identity = req.identity
    identity.status = new_status if decision != D.START_REVIEW else VS.UNDER_REVIEW
    identity.reviewer = reviewer
    identity.provider = "manual"
    identity.rejection_reason = reason[:255] if decision in (D.REJECT, D.REQUEST_CORRECTION) else ""
    if decision == D.APPROVE:
        identity.verified_at = timezone.now()
    identity.save()
    VerificationDecision.objects.create(kind="IDENTITY", decision=decision, resulting_status=new_status,
                                        decided_by=reviewer, reason=reason, identity_request=req)
    audit.record(f"identity.review.{decision.lower()}", actor=reviewer, target=req, request=request,
                 metadata={"status": new_status})
    if decision != D.START_REVIEW:
        notify(identity.user, "identity_decision", {"status": VS(new_status).label}, link="/accounts/identity/")
    return req


@transaction.atomic
def decide_property(reviewer, req, decision, reason="", request=None):
    from apps.properties.models import PropertyVerificationRequest

    req = PropertyVerificationRequest.objects.select_for_update().select_related("property").get(pk=req.pk)
    validate_decision(decision, reason)
    _assert_reviewer(reviewer, req, {req.property.landlord_id})
    if req.status not in OPEN:
        raise TransitionError(_("This request is already closed."))
    new_status = decision_to_status(decision, VS.MANUALLY_REVIEWED)
    req.status, req.assigned_reviewer = new_status, reviewer
    if decision != D.START_REVIEW:
        req.decided_at = timezone.now()
    req.save()
    prop = req.property
    prop.verification_status = new_status
    prop.save(update_fields=["verification_status", "updated_at"])
    VerificationDecision.objects.create(kind="PROPERTY", decision=decision, resulting_status=new_status,
                                        decided_by=reviewer, reason=reason, property_request=req)
    audit.record(f"property.review.{decision.lower()}", actor=reviewer, target=prop, request=request,
                 metadata={"status": new_status})
    if decision != D.START_REVIEW:
        notify(prop.landlord, "property_decision", {"reference": prop.reference, "status": VS(new_status).label},
               link=f"/properties/{prop.pk}/")
    return req
