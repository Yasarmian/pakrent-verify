"""Daily scheduled jobs. Idempotent: notifications carry dedupe keys and every status change goes through the
state machine, so running the job twice on the same day has no additional effect."""
import logging
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.audit import services as audit
from apps.core.exceptions import DomainError
from apps.core.models import OPEN_VERIFICATION_STATUSES
from apps.notifications.services import notify_many

from .models import OCCUPYING_STATUSES, AgreementStatus as S, RentalAgreement
from .services import _transition, activate_agreement, lock_agreement, stakeholders

log = logging.getLogger(__name__)
REMINDER_DAYS = (30, 15, 7, 0)


def send_expiry_reminders(today):
    sent = 0
    for days in REMINDER_DAYS:
        for ag in RentalAgreement.objects.filter(status__in=OCCUPYING_STATUSES, end_date=today + timedelta(days=days)):
            notify_many(stakeholders(ag), "agreement_expiring",
                        {"reference": ag.reference, "days": days, "end_date": ag.end_date.isoformat()},
                        dedupe_key=f"expiring:{ag.pk}:{days}", link=f"/agreements/{ag.pk}/")
            sent += 1
    return sent


def expire_agreements(today):
    count = 0
    for pk in RentalAgreement.objects.filter(status__in=OCCUPYING_STATUSES, end_date__lt=today).values_list(
            "pk", flat=True):
        with transaction.atomic():
            ag = lock_agreement(RentalAgreement.objects.get(pk=pk))
            if ag.status not in OCCUPYING_STATUSES or ag.end_date >= today:
                continue
            _transition(ag, S.EXPIRED, reason="End date reached", action="expired")
            ag.renewal_requests.filter(status="PENDING").update(status="CANCELLED")
            ag.termination_requests.filter(status="PENDING").update(status="CANCELLED")
            unit = ag.unit
            if not unit.agreements.filter(status__in=OCCUPYING_STATUSES).exclude(pk=ag.pk).exists():
                unit.occupancy = "AVAILABLE"
                unit.save(update_fields=["occupancy", "updated_at"])
            notify_many(stakeholders(ag), "agreement_expired", {"reference": ag.reference},
                        dedupe_key=f"expired:{ag.pk}", link=f"/agreements/{ag.pk}/")
            count += 1
    return count


def activate_due(today):
    count = 0
    for ag in RentalAgreement.objects.filter(status=S.READY_FOR_ACTIVATION, start_date__lte=today):
        try:
            activate_agreement(ag, system=True)
            count += 1
        except DomainError as exc:
            log.warning("Auto-activation of %s skipped: %s", ag.reference, exc.message)
            audit.record("agreement.auto_activate", target=ag, outcome="FAILURE", metadata={"error": exc.code})
    return count


def registration_deadline_reminders(now):
    from apps.registrations.models import PoliceRegistrationRequest

    count = 0
    qs = PoliceRegistrationRequest.objects.filter(status__in=OPEN_VERIFICATION_STATUSES, deadline_at__isnull=False,
                                                  deadline_at__lte=now + timedelta(days=2)).select_related("agreement")
    for r in qs:
        ag = r.agreement
        notify_many([ag.landlord, ag.prepared_by_dealer], "registration_deadline",
                    {"reference": ag.reference, "deadline": timezone.localtime(r.deadline_at).date().isoformat()},
                    dedupe_key=f"regdeadline:{r.pk}:{timezone.localdate(now).isoformat()}",
                    link=f"/agreements/{ag.pk}/")
        count += 1
    return count


def run_all(today=None):
    today = today or timezone.localdate()
    result = {"activated": activate_due(today), "expired": expire_agreements(today),
              "expiry_reminders": send_expiry_reminders(today),
              "registration_reminders": registration_deadline_reminders(timezone.now())}
    audit.record("jobs.daily", metadata={k: v for k, v in result.items()} | {"date": today.isoformat()})
    cp = audit.create_checkpoint()  # signed checkpoint after the day's entries; export off-site for tamper evidence
    result["checkpoint_entries"] = cp.entry_count if cp else 0
    return result
