from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.core.models import UUIDModel, VerificationStatus


class PoliceRegistrationRequest(UUIDModel):
    agreement = models.ForeignKey("agreements.RentalAgreement", on_delete=models.PROTECT,
                                  related_name="registration_requests")
    version = models.ForeignKey("agreements.AgreementVersion", on_delete=models.PROTECT,
                                related_name="registration_requests")
    police_station = models.ForeignKey("jurisdictions.PoliceStation", on_delete=models.PROTECT,
                                       related_name="registration_requests")
    assigned_officer = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                         related_name="registration_queue")
    status = models.CharField(max_length=40, choices=VerificationStatus.choices, default=VerificationStatus.PENDING)
    provider = models.CharField(max_length=20)
    is_simulated = models.BooleanField(default=True)
    registration_reference = models.CharField(max_length=80, blank=True,
                                              help_text="SIMULATED-... for demo; official number only when authorised")
    submitted_at = models.DateTimeField(auto_now_add=True)
    deadline_at = models.DateTimeField(null=True, blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-submitted_at"]
        indexes = [models.Index(fields=["police_station", "status"])]
        constraints = [
            models.UniqueConstraint(fields=["version"], condition=Q(status__in=[
                "PENDING", "UNDER_REVIEW", "ADDITIONAL_INFORMATION_REQUIRED"]), name="one_open_registration_per_version"),
            models.CheckConstraint(condition=~Q(is_simulated=True, status="OFFICIALLY_CONFIRMED"),
                                   name="simulated_registration_never_official"),
        ]

    @property
    def reference(self):
        return self.agreement.reference

    @property
    def reference_suffix(self):
        return str(self.pk).split("-")[0].upper()

    @property
    def is_official(self):
        return self.status == VerificationStatus.OFFICIALLY_CONFIRMED and not self.is_simulated
