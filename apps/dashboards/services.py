"""Dashboard figures. Every query is scoped to the caller's authorisation; nothing here is invented."""
from datetime import timedelta

from django.db.models import Count, Q, Sum
from django.utils import timezone

from apps.agreements.models import IN_PROGRESS_STATUSES, OCCUPYING_STATUSES, RentalAgreement
from apps.core.models import OPEN_VERIFICATION_STATUSES
from apps.jurisdictions.services import admin_district_ids, district_ids_for, station_ids_for


def _status_counts(qs):
    return dict(qs.values_list("status").annotate(n=Count("id")).values_list("status", "n"))


def landlord_summary(user):
    from apps.properties.models import Property, PropertyUnit

    today = timezone.localdate()
    units = PropertyUnit.objects.filter(property__landlord=user, is_active=True)
    ags = RentalAgreement.objects.filter(landlord=user)
    occupied, total = units.filter(occupancy="OCCUPIED").count(), units.count()
    return {
        "units_label": f"{occupied} / {total}",
        "properties": Property.objects.filter(landlord=user, is_active=True).count(),
        "units": units.count(), "occupied": units.filter(occupancy="OCCUPIED").count(),
        "available": units.filter(occupancy="AVAILABLE").count(),
        "active": ags.filter(status__in=OCCUPYING_STATUSES).count(),
        "pending": ags.filter(status__in=IN_PROGRESS_STATUSES).count(),
        "expiring": list(ags.filter(status__in=OCCUPYING_STATUSES, end_date__lte=today + timedelta(days=60))
                         .order_by("end_date").values("pk", "reference", "end_date")[:5]),
        "outstanding": _outstanding(ags),
        "status_counts": _status_counts(ags),
    }


def _outstanding(agreements):
    from apps.payments.models import RentalPaymentRecord

    due = RentalPaymentRecord.objects.filter(agreement__in=agreements, due_date__lte=timezone.localdate()).aggregate(
        due=Sum("amount_due"), received=Sum("amount_received"))
    return float((due["due"] or 0) - (due["received"] or 0))


def tenant_summary(user):
    ags = RentalAgreement.objects.filter(parties__user=user, parties__role__in=["TENANT", "CO_TENANT"],
                                         parties__status="ACCEPTED").distinct()
    current = ags.filter(status__in=OCCUPYING_STATUSES).select_related("current_version", "current_version__terms",
                                                                       "property", "unit").first()
    return {"current": current, "history_count": ags.exclude(status__in=OCCUPYING_STATUSES).count(),
            "pending_actions": ags.filter(status__in=["AWAITING_TENANT_REVIEW", "AWAITING_PARTY_CONSENT"]).count(),
            "outstanding": _outstanding(ags), "agreements": ags.order_by("-created_at")[:5]}


def dealer_summary(user):
    ags = RentalAgreement.objects.filter(prepared_by_dealer=user)
    return {"prepared": ags.count(), "pending": ags.filter(status__in=IN_PROGRESS_STATUSES).count(),
            "completed": ags.filter(status__in=OCCUPYING_STATUSES + ["EXPIRED", "TERMINATED"]).count(),
            "landlords": ags.values("landlord").distinct().count(),
            "tenants": ags.filter(parties__role__in=["TENANT", "CO_TENANT"]).values("parties__user").distinct().count(),
            "recent": ags.order_by("-updated_at")[:5]}


def legal_summary(user):
    from apps.identities.models import IdentityVerificationRequest
    from apps.properties.models import PropertyVerificationRequest
    from apps.verification.models import LegalVerificationRequest, VerificationDecision

    mine = LegalVerificationRequest.objects.filter(Q(assigned_officer=user) | Q(
        assigned_officer__isnull=True, district_id__in=district_ids_for(user, "LEGAL_OFFICER")))
    decisions = VerificationDecision.objects.filter(decided_by=user)
    counts = [decisions.filter(decision=d).count() for d in ("APPROVE", "REJECT", "REQUEST_CORRECTION")]
    return {"decisions_label": " / ".join(map(str, counts)),"assigned": mine.count(), "pending": mine.filter(status__in=OPEN_VERIFICATION_STATUSES).count(),
            "approved": decisions.filter(decision="APPROVE").count(),
            "rejected": decisions.filter(decision="REJECT").count(),
            "corrections": decisions.filter(decision="REQUEST_CORRECTION").count(),
            "identity_pending": IdentityVerificationRequest.objects.filter(
                Q(assigned_reviewer=user) | Q(assigned_reviewer__isnull=True),
                status__in=OPEN_VERIFICATION_STATUSES).exclude(identity__user=user).count(),
            "property_pending": PropertyVerificationRequest.objects.filter(
                Q(assigned_reviewer=user) | Q(assigned_reviewer__isnull=True),
                status__in=OPEN_VERIFICATION_STATUSES).exclude(property__landlord=user).count()}


def police_summary(user):
    from apps.registrations.models import PoliceRegistrationRequest

    qs = PoliceRegistrationRequest.objects.filter(police_station_id__in=station_ids_for(user))
    counts = _status_counts(qs)
    return {"new": qs.filter(status="PENDING", assigned_officer__isnull=True).count(),
            "pending": counts.get("PENDING", 0), "under_review": counts.get("UNDER_REVIEW", 0),
            "approved": counts.get("SIMULATED_APPROVAL", 0) + counts.get("OFFICIALLY_CONFIRMED", 0),
            "simulated": counts.get("SIMULATED_APPROVAL", 0), "official": counts.get("OFFICIALLY_CONFIRMED", 0),
            "rejected": counts.get("REJECTED", 0), "corrections": counts.get("ADDITIONAL_INFORMATION_REQUIRED", 0),
            "overdue": qs.filter(status__in=OPEN_VERIFICATION_STATUSES, deadline_at__lt=timezone.now()).count(),
            "recent": qs.select_related("agreement").order_by("-submitted_at")[:6]}


def admin_summary(user, system=False):
    """Aggregate statistics. District/provincial admins are limited to their districts."""
    from apps.accounts.models import User, UserRole
    from apps.audit.models import SecurityEvent
    from apps.properties.models import Property

    ags = RentalAgreement.objects.all()
    props = Property.objects.all()
    if not system:
        districts = admin_district_ids(user)
        ags, props = ags.filter(property__district_id__in=districts), props.filter(district_id__in=districts)
    by_district = list(ags.values("property__district__name").annotate(n=Count("id")).order_by("-n")[:10])
    data = {"properties": props.count(), "agreements": ags.count(),
            "active": ags.filter(status__in=OCCUPYING_STATUSES).count(),
            "pending_verifications": ags.filter(status__in=["LEGAL_REVIEW_PENDING", "REGISTRATION_PENDING"]).count(),
            "registration": _status_counts_field(ags, "registration_status"),
            "status_counts": _status_counts(ags),
            "by_district": {"labels": [r["property__district__name"] for r in by_district],
                            "values": [r["n"] for r in by_district], "label": "Agreements"}}
    if system:
        data.update({"users": User.objects.count(),
                     "pending_roles": UserRole.objects.filter(status="PENDING").count(),
                     "security_events_7d": SecurityEvent.objects.filter(
                         created_at__gte=timezone.now() - timedelta(days=7)).count(),
                     "high_security_events": SecurityEvent.objects.filter(severity="HIGH", resolved=False).count()})
    return data


def _status_counts_field(qs, field):
    return dict(qs.values_list(field).annotate(n=Count("id")).values_list(field, "n"))
