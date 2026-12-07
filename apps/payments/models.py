from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.models import UUIDModel


class RentalPaymentRecord(UUIDModel):
    """Optional record-keeping only. No money is processed and no card data is stored."""

    class Status(models.TextChoices):
        PENDING = "PENDING", _("Pending")
        PAID = "PAID", _("Paid")
        PARTIAL = "PARTIAL", _("Partially paid")
        OVERDUE = "OVERDUE", _("Overdue")

    class Method(models.TextChoices):
        CASH = "CASH", _("Cash")
        BANK_TRANSFER = "BANK_TRANSFER", _("Bank transfer")
        CHEQUE = "CHEQUE", _("Cheque")
        JAZZCASH = "JAZZCASH", _("JazzCash (recorded manually)")
        EASYPAISA = "EASYPAISA", _("Easypaisa (recorded manually)")
        OTHER = "OTHER", _("Other")

    agreement = models.ForeignKey("agreements.RentalAgreement", on_delete=models.CASCADE, related_name="payments")
    period_start = models.DateField(help_text="First day of the rent period")
    due_date = models.DateField()
    amount_due = models.DecimalField(max_digits=12, decimal_places=2)
    amount_received = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    payment_date = models.DateField(null=True, blank=True)
    method = models.CharField(max_length=14, choices=Method.choices, blank=True)
    receipt_reference = models.CharField(max_length=60, blank=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="+")
    tenant_acknowledged_at = models.DateTimeField(null=True, blank=True)
    notes = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["agreement", "period_start"]
        constraints = [
            models.UniqueConstraint(fields=["agreement", "period_start"], name="uniq_payment_period"),
            models.CheckConstraint(condition=Q(amount_due__gt=0) & Q(amount_received__gte=0),
                                   name="payment_amounts_valid"),
            models.CheckConstraint(condition=Q(amount_received__lte=F("amount_due") * 2), name="payment_not_absurd"),
        ]

    @property
    def status(self):
        if self.amount_received >= self.amount_due:
            return self.Status.PAID
        if self.due_date < timezone.localdate():
            return self.Status.OVERDUE
        if self.amount_received > 0:
            return self.Status.PARTIAL
        return self.Status.PENDING

    @property
    def outstanding(self):
        return max(self.amount_due - self.amount_received, 0)
