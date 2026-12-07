from calendar import monthrange
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.audit import services as audit
from apps.core.exceptions import AuthorizationError, DomainError
from apps.notifications.services import notify_many

from .models import RentalPaymentRecord


def _add_months(d, n):
    y, m = divmod(d.month - 1 + n, 12)
    year, month = d.year + y, m + 1
    return date(year, month, min(d.day, monthrange(year, month)[1]))


def generate_schedule(agreement):
    """Create one record per rent period (idempotent; existing periods are left untouched)."""
    terms = agreement.current_version.terms
    rows, period, i = [], terms.start_date, 0
    while period <= terms.end_date:
        steps = i // terms.rent_increase_interval_months if terms.rent_increase_percent else 0
        amount = terms.monthly_rent * (1 + terms.rent_increase_percent / Decimal(100)) ** steps
        due = _add_months(date(terms.start_date.year, terms.start_date.month, 1), i)
        due = due.replace(day=min(terms.payment_due_day, monthrange(due.year, due.month)[1]))
        if due < period:
            due = period
        rows.append(RentalPaymentRecord(agreement=agreement, period_start=period, due_date=due,
                                        amount_due=amount.quantize(Decimal("0.01"), ROUND_HALF_UP)))
        i += 1
        period = _add_months(terms.start_date, i)
    RentalPaymentRecord.objects.bulk_create(rows, ignore_conflicts=True)
    return len(rows)


@transaction.atomic
def record_payment(user, record, *, amount_received, payment_date, method, receipt_reference="", notes="",
                   request=None):
    record = RentalPaymentRecord.objects.select_for_update().select_related("agreement").get(pk=record.pk)
    if record.agreement.landlord_id != user.pk:
        raise AuthorizationError(_("Only the landlord records payments received."))
    amount = Decimal(str(amount_received))
    if amount < 0 or amount > record.amount_due * 2:
        raise DomainError(_("Enter a valid amount."))
    if payment_date and payment_date > timezone.localdate():
        raise DomainError(_("Payment date cannot be in the future."))
    if method not in RentalPaymentRecord.Method.values:
        raise DomainError(_("Select a payment method."))
    record.amount_received, record.payment_date, record.method = amount, payment_date, method
    record.receipt_reference, record.notes, record.recorded_by = receipt_reference[:60], notes[:255], user
    record.tenant_acknowledged_at = None  # changed figures need fresh acknowledgment
    record.save()
    audit.record("payment.recorded", actor=user, target=record.agreement, request=request,
                 metadata={"period": record.period_start.isoformat()})
    tenants = [p.user for p in record.agreement.parties.filter(role__in=["TENANT", "CO_TENANT"], status="ACCEPTED")]
    notify_many(tenants, "payment_recorded", {"reference": record.agreement.reference,
                                              "period": record.period_start.strftime("%b %Y")},
                link=f"/agreements/{record.agreement_id}/payments/")
    return record


@transaction.atomic
def acknowledge_payment(user, record, request=None):
    record = RentalPaymentRecord.objects.select_for_update().select_related("agreement").get(pk=record.pk)
    if not record.agreement.parties.filter(user=user, role__in=["TENANT", "CO_TENANT"], status="ACCEPTED").exists():
        raise AuthorizationError(_("Only a tenant of this agreement can acknowledge payments."))
    if record.amount_received <= 0:
        raise DomainError(_("Nothing has been recorded for this period yet."))
    record.tenant_acknowledged_at = timezone.now()
    record.save(update_fields=["tenant_acknowledged_at", "updated_at"])
    audit.record("payment.acknowledged", actor=user, target=record.agreement, request=request)
    return record


def outstanding_summary(agreement):
    today = timezone.localdate()
    due = [r for r in agreement.payments.all() if r.due_date <= today]
    return {"periods_due": len(due), "total_due": sum((r.amount_due for r in due), Decimal(0)),
            "total_received": sum((r.amount_received for r in due), Decimal(0)),
            "outstanding": sum((r.outstanding for r in due), Decimal(0)),
            "overdue_count": sum(1 for r in due if r.status == "OVERDUE")}
