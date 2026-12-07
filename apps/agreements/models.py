import builtins
import secrets

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.crypto import EncryptedTextField
from apps.core.models import TimeStampedModel, UUIDModel, VerificationStatus


class AgreementStatus(models.TextChoices):
    DRAFT = "DRAFT", _("Draft")
    INVITATION_SENT = "INVITATION_SENT", _("Invitation sent")
    AWAITING_TENANT_REVIEW = "AWAITING_TENANT_REVIEW", _("Awaiting tenant review")
    CORRECTION_REQUESTED = "CORRECTION_REQUESTED", _("Correction requested")
    AWAITING_PARTY_CONSENT = "AWAITING_PARTY_CONSENT", _("Awaiting party consent")
    PARTIES_CONFIRMED = "PARTIES_CONFIRMED", _("Parties confirmed")
    LEGAL_REVIEW_PENDING = "LEGAL_REVIEW_PENDING", _("Legal review pending")
    REGISTRATION_PENDING = "REGISTRATION_PENDING", _("Registration pending")
    READY_FOR_ACTIVATION = "READY_FOR_ACTIVATION", _("Ready for activation")
    ACTIVE = "ACTIVE", _("Active")
    RENEWAL_REQUESTED = "RENEWAL_REQUESTED", _("Renewal requested")
    TERMINATION_REQUESTED = "TERMINATION_REQUESTED", _("Termination requested")
    EXPIRED = "EXPIRED", _("Expired")
    TERMINATED = "TERMINATED", _("Terminated")
    CANCELLED = "CANCELLED", _("Cancelled")


OCCUPYING_STATUSES = [AgreementStatus.ACTIVE, AgreementStatus.RENEWAL_REQUESTED, AgreementStatus.TERMINATION_REQUESTED]
EDITABLE_STATUSES = [AgreementStatus.DRAFT, AgreementStatus.CORRECTION_REQUESTED]
IN_PROGRESS_STATUSES = [AgreementStatus.DRAFT, AgreementStatus.INVITATION_SENT, AgreementStatus.AWAITING_TENANT_REVIEW,
                        AgreementStatus.CORRECTION_REQUESTED, AgreementStatus.AWAITING_PARTY_CONSENT,
                        AgreementStatus.PARTIES_CONFIRMED, AgreementStatus.LEGAL_REVIEW_PENDING,
                        AgreementStatus.REGISTRATION_PENDING, AgreementStatus.READY_FOR_ACTIVATION]


def new_agreement_reference():
    return f"PRV-AG-{timezone.localdate():%Y}-{secrets.token_hex(4).upper()}"


class AgreementTemplate(TimeStampedModel):
    """Clause text used to render previews and PDFs. Versioned; the template code+version is part of the
    hashed agreement content so a template edit can never silently alter an agreed document."""

    code = models.SlugField(max_length=60)
    version = models.PositiveIntegerField(default=1)
    language = models.CharField(max_length=5, choices=settings.LANGUAGES, default="en")
    name = models.CharField(max_length=120)
    province = models.ForeignKey("jurisdictions.Province", null=True, blank=True, on_delete=models.PROTECT)
    purpose = models.CharField(max_length=12, choices=[("RESIDENTIAL", _("Residential")), ("COMMERCIAL", _("Commercial"))],
                               default="RESIDENTIAL")
    clauses = models.JSONField(default=list, help_text="Ordered list of {title, text} clauses (Django template syntax)")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["code", "-version"]
        constraints = [models.UniqueConstraint(fields=["code", "version", "language"], name="uniq_template_version")]

    def __str__(self):
        return f"{self.name} v{self.version} [{self.language}]"


class RentalAgreement(UUIDModel):
    reference = models.CharField(max_length=24, unique=True, default=new_agreement_reference, editable=False)
    property = models.ForeignKey("properties.Property", on_delete=models.PROTECT, related_name="agreements")
    unit = models.ForeignKey("properties.PropertyUnit", on_delete=models.PROTECT, related_name="agreements")
    landlord = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="landlord_agreements")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    prepared_by_dealer = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                           related_name="dealer_agreements")
    template = models.ForeignKey(AgreementTemplate, null=True, blank=True, on_delete=models.PROTECT)
    language = models.CharField(max_length=5, choices=settings.LANGUAGES, default="en")
    status = models.CharField(max_length=24, choices=AgreementStatus.choices, default=AgreementStatus.DRAFT, db_index=True)
    legal_status = models.CharField(max_length=40, choices=VerificationStatus.choices,
                                    default=VerificationStatus.NOT_SUBMITTED)
    registration_status = models.CharField(max_length=40, choices=VerificationStatus.choices,
                                           default=VerificationStatus.NOT_SUBMITTED)
    is_exclusive = models.BooleanField(default=True, help_text="Exclusive possession of the unit")
    current_version = models.ForeignKey("AgreementVersion", null=True, blank=True, on_delete=models.PROTECT,
                                        related_name="+")
    police_station = models.ForeignKey("jurisdictions.PoliceStation", null=True, blank=True, on_delete=models.PROTECT,
                                       related_name="agreements")
    policy = models.ForeignKey("jurisdictions.JurisdictionPolicy", null=True, blank=True, on_delete=models.PROTECT)
    renewal_of = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="renewals")
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    activated_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    status_reason = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["landlord", "status"]), models.Index(fields=["police_station", "status"]),
                   models.Index(fields=["end_date"])]
        constraints = [
            # A unit can have at most one occupying exclusive agreement at any moment (enforced by PostgreSQL).
            models.UniqueConstraint(fields=["unit"], condition=Q(is_exclusive=True, status__in=OCCUPYING_STATUSES),
                                    name="one_active_exclusive_tenancy_per_unit"),
            models.CheckConstraint(condition=Q(end_date__isnull=True) | Q(start_date__isnull=True)
                                   | Q(end_date__gt=F("start_date")), name="agreement_dates_order"),
        ]

    def __str__(self):
        return self.reference

    @builtins.property
    def is_editable(self):
        return self.status in EDITABLE_STATUSES

    @builtins.property
    def is_simulated_registration(self):
        return self.registration_status == VerificationStatus.SIMULATED_APPROVAL


class AgreementParty(UUIDModel):
    class Role(models.TextChoices):
        LANDLORD = "LANDLORD", _("Landlord")
        TENANT = "TENANT", _("Tenant")
        CO_TENANT = "CO_TENANT", _("Joint tenant")

    class Status(models.TextChoices):
        INVITED = "INVITED", _("Invited")
        ACCEPTED = "ACCEPTED", _("Accepted")
        REJECTED = "REJECTED", _("Declined")
        REMOVED = "REMOVED", _("Removed")

    agreement = models.ForeignKey(RentalAgreement, on_delete=models.CASCADE, related_name="parties")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
                             related_name="agreement_parties")
    role = models.CharField(max_length=10, choices=Role.choices)
    display_name = models.CharField(max_length=150)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.INVITED)
    is_signatory = models.BooleanField(default=True)
    joined_at = models.DateTimeField(null=True, blank=True)
    reviewed_version = models.ForeignKey("AgreementVersion", null=True, blank=True, on_delete=models.SET_NULL,
                                         related_name="+", help_text="Version whose terms this party accepted")

    class Meta:
        ordering = ["role", "created_at"]
        constraints = [models.UniqueConstraint(fields=["agreement", "user"], condition=Q(user__isnull=False)
                                               & ~Q(status="REMOVED"), name="uniq_party_user")]

    def __str__(self):
        return f"{self.display_name} ({self.role})"

    @property
    def is_tenant_side(self):
        return self.role in (self.Role.TENANT, self.Role.CO_TENANT)


class AgreementVersion(UUIDModel):
    """Immutable snapshot of agreed content once locked. Edits after locking create a new version."""

    class Status(models.TextChoices):
        DRAFT = "DRAFT", _("Draft (editable)")
        LOCKED = "LOCKED", _("Locked for review and consent")
        SUPERSEDED = "SUPERSEDED", _("Superseded")

    agreement = models.ForeignKey(RentalAgreement, on_delete=models.CASCADE, related_name="versions")
    version_number = models.PositiveIntegerField()
    previous_version = models.OneToOneField("self", null=True, blank=True, on_delete=models.PROTECT,
                                            related_name="next_version")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT)
    content = models.JSONField(default=dict, blank=True, help_text="Canonical snapshot (set when locked)")
    content_hash = models.CharField(max_length=64, blank=True, db_index=True)
    change_summary = models.CharField(max_length=255, blank=True)
    locked_at = models.DateTimeField(null=True, blank=True)
    superseded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["agreement", "-version_number"]
        constraints = [
            models.UniqueConstraint(fields=["agreement", "version_number"], name="uniq_version_number"),
            models.CheckConstraint(condition=Q(status="DRAFT") | ~Q(content_hash=""), name="locked_version_has_hash"),
        ]

    def __str__(self):
        return f"{self.agreement.reference} v{self.version_number}"

    def save(self, *args, **kwargs):
        if self.pk and not self._state.adding:
            stored = AgreementVersion.objects.filter(pk=self.pk).values("locked_at", "content_hash").first()
            if stored and stored["locked_at"] and stored["content_hash"] != self.content_hash:
                raise ValidationError("Locked agreement versions are immutable.")
        super().save(*args, **kwargs)


class AgreementTerms(TimeStampedModel):
    """Structured rental terms of one version (all money as Decimal)."""

    class Purpose(models.TextChoices):
        RESIDENTIAL = "RESIDENTIAL", _("Residential")
        COMMERCIAL = "COMMERCIAL", _("Commercial")

    version = models.OneToOneField(AgreementVersion, on_delete=models.CASCADE, related_name="terms")
    purpose = models.CharField(max_length=12, choices=Purpose.choices, default=Purpose.RESIDENTIAL)
    currency = models.CharField(max_length=3, default="PKR")
    monthly_rent = models.DecimalField(max_digits=12, decimal_places=2)
    security_deposit = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    advance_rent = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    start_date = models.DateField()
    end_date = models.DateField()
    possession_date = models.DateField(null=True, blank=True)
    payment_due_day = models.PositiveSmallIntegerField(default=5)
    rent_increase_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    rent_increase_interval_months = models.PositiveSmallIntegerField(default=12)
    notice_period_days = models.PositiveSmallIntegerField(default=30)
    utilities_responsibility = models.TextField(max_length=1000, blank=True)
    maintenance_responsibility = models.TextField(max_length=1000, blank=True)
    usage_restrictions = models.TextField(max_length=1000, blank=True)
    subletting_allowed = models.BooleanField(default=False)
    subletting_conditions = models.TextField(max_length=1000, blank=True)
    damage_responsibility = models.TextField(max_length=1000, blank=True)
    termination_conditions = models.TextField(max_length=1500, blank=True)
    additional_conditions = models.TextField(max_length=3000, blank=True)

    class Meta:
        verbose_name_plural = "agreement terms"
        constraints = [
            models.CheckConstraint(condition=Q(monthly_rent__gt=0), name="terms_rent_positive"),
            models.CheckConstraint(condition=Q(security_deposit__gte=0) & Q(advance_rent__gte=0),
                                   name="terms_money_nonnegative"),
            models.CheckConstraint(condition=Q(end_date__gt=F("start_date")), name="terms_dates_order"),
            models.CheckConstraint(condition=Q(payment_due_day__gte=1) & Q(payment_due_day__lte=28),
                                   name="terms_due_day_range"),
            models.CheckConstraint(condition=Q(rent_increase_percent__gte=0) & Q(rent_increase_percent__lte=100),
                                   name="terms_increase_range"),
            models.CheckConstraint(condition=Q(rent_increase_interval_months__gte=1), name="terms_interval_positive"),
        ]

    @property
    def duration_months(self):
        return months_between(self.start_date, self.end_date)


def months_between(start, end):
    """Whole months covered by an inclusive [start, end] period (e.g. 1 Jan - 31 Dec = 12)."""
    from datetime import timedelta

    e = end + timedelta(days=1)
    months = (e.year - start.year) * 12 + (e.month - start.month)
    if e.day < start.day:
        months -= 1
    return max(months, 0)


class AgreementInvitation(UUIDModel):
    class Status(models.TextChoices):
        PENDING = "PENDING", _("Pending")
        ACCEPTED = "ACCEPTED", _("Accepted")
        REJECTED = "REJECTED", _("Rejected")
        EXPIRED = "EXPIRED", _("Expired")
        REVOKED = "REVOKED", _("Revoked")

    agreement = models.ForeignKey(RentalAgreement, on_delete=models.CASCADE, related_name="invitations")
    party = models.ForeignKey(AgreementParty, on_delete=models.CASCADE, related_name="invitations")
    email = models.EmailField()
    token_hash = models.CharField(max_length=64, unique=True)
    invited_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    expires_at = models.DateTimeField()
    responded_at = models.DateTimeField(null=True, blank=True)
    responded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name="+")
    response_note = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["party"], condition=Q(status="PENDING"),
                                               name="one_pending_invitation_per_party")]


class Witness(UUIDModel):
    """References, witnesses and co-occupants (one table; they differ only by `kind`).

    Collected only where the applicable policy requires it (e.g. two references with CNIC details and male
    occupants over 14 under KP Act 2014, s.3(3) and s.4(1)(d)). Identity numbers are encrypted."""

    class Kind(models.TextChoices):
        REFERENCE = "REFERENCE", _("Reference")
        WITNESS = "WITNESS", _("Witness")
        OCCUPANT = "OCCUPANT", _("Occupant")

    agreement = models.ForeignKey(RentalAgreement, on_delete=models.CASCADE, related_name="witnesses")
    kind = models.CharField(max_length=10, choices=Kind.choices)
    full_name = models.CharField(max_length=150)
    relationship = models.CharField(max_length=60, blank=True)
    identity_number_encrypted = EncryptedTextField(blank=True)
    identity_last_digit = models.CharField(max_length=1, blank=True)
    mobile_encrypted = EncryptedTextField(blank=True)
    age = models.PositiveSmallIntegerField(null=True, blank=True)
    notice_acknowledged = models.BooleanField(default=False,
                                              help_text="Submitter confirms the person was told their data is shared")
    added_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["kind", "created_at"]
        constraints = [models.CheckConstraint(condition=Q(notice_acknowledged=True), name="witness_notice_required")]


class RenewalRequest(UUIDModel):
    class Status(models.TextChoices):
        PENDING = "PENDING", _("Pending other party")
        ACCEPTED = "ACCEPTED", _("Accepted - renewal draft created")
        REJECTED = "REJECTED", _("Declined")
        CANCELLED = "CANCELLED", _("Cancelled")
        COMPLETED = "COMPLETED", _("Completed")

    agreement = models.ForeignKey(RentalAgreement, on_delete=models.CASCADE, related_name="renewal_requests")
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    proposed_end_date = models.DateField()
    proposed_monthly_rent = models.DecimalField(max_digits=12, decimal_places=2)
    notes = models.TextField(max_length=1000, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    responded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name="+")
    responded_at = models.DateTimeField(null=True, blank=True)
    renewal_agreement = models.OneToOneField(RentalAgreement, null=True, blank=True, on_delete=models.SET_NULL,
                                             related_name="origin_renewal_request")

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["agreement"], condition=Q(status__in=["PENDING", "ACCEPTED"]),
                                    name="one_open_renewal"),
            models.CheckConstraint(condition=Q(proposed_monthly_rent__gt=0), name="renewal_rent_positive"),
        ]


class TerminationRequest(UUIDModel):
    class Status(models.TextChoices):
        PENDING = "PENDING", _("Pending acknowledgment")
        MUTUAL = "MUTUAL", _("Mutually agreed")
        DISPUTED = "DISPUTED", _("Disputed")
        COMPLETED = "COMPLETED", _("Completed")
        CANCELLED = "CANCELLED", _("Cancelled")

    agreement = models.ForeignKey(RentalAgreement, on_delete=models.CASCADE, related_name="termination_requests")
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    reason = models.TextField(max_length=1500)
    notice_date = models.DateField(default=timezone.localdate)
    intended_vacation_date = models.DateField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    acknowledged_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                        related_name="+")
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    response_note = models.CharField(max_length=500, blank=True)
    legal_decision_note = models.TextField(max_length=1500, blank=True,
                                           help_text="Decision recorded by an authorised legal reviewer, if any")
    legal_decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                         related_name="+")
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["agreement"], condition=Q(status__in=["PENDING", "MUTUAL", "DISPUTED"]),
                                    name="one_open_termination"),
            models.CheckConstraint(condition=Q(intended_vacation_date__gte=F("notice_date")),
                                   name="termination_dates_order"),
        ]
