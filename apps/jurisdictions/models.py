"""Administrative hierarchy: Pakistan > Province > District > Tehsil > Police station > Jurisdiction (locality).

Records flagged `is_demo_data` were created by the demonstration seed and must be checked against official
sources before any real use.
"""
from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.models import TimeStampedModel


class Province(TimeStampedModel):
    code = models.CharField(max_length=8, unique=True)
    name = models.CharField(max_length=80, unique=True)
    name_ur = models.CharField(max_length=80, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class District(TimeStampedModel):
    province = models.ForeignKey(Province, on_delete=models.PROTECT, related_name="districts")
    code = models.CharField(max_length=12, unique=True)
    name = models.CharField(max_length=80)
    name_ur = models.CharField(max_length=80, blank=True)
    is_active = models.BooleanField(default=True)
    is_demo_data = models.BooleanField(default=False)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["province", "name"], name="uniq_district_name")]

    def __str__(self):
        return self.name


class Tehsil(TimeStampedModel):
    district = models.ForeignKey(District, on_delete=models.PROTECT, related_name="tehsils")
    name = models.CharField(max_length=80)
    name_ur = models.CharField(max_length=80, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["district", "name"], name="uniq_tehsil_name")]

    def __str__(self):
        return f"{self.name} ({self.district.name})"


class PoliceStation(TimeStampedModel):
    district = models.ForeignKey(District, on_delete=models.PROTECT, related_name="police_stations")
    tehsil = models.ForeignKey(Tehsil, null=True, blank=True, on_delete=models.SET_NULL, related_name="police_stations")
    code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=120)
    office_address = models.CharField(max_length=255, blank=True)
    is_active = models.BooleanField(default=True)
    is_demo_data = models.BooleanField(default=False)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["district", "name"], name="uniq_station_name")]

    def __str__(self):
        return self.name


class Jurisdiction(TimeStampedModel):
    """Maps a locality (area / mohalla / sector) within a tehsil to the police station that covers it."""

    tehsil = models.ForeignKey(Tehsil, on_delete=models.PROTECT, related_name="jurisdictions")
    police_station = models.ForeignKey(PoliceStation, on_delete=models.PROTECT, related_name="jurisdictions")
    area_name = models.CharField(max_length=120)
    postal_code = models.CharField(max_length=10, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["area_name"]
        constraints = [models.UniqueConstraint(fields=["tehsil", "area_name"], name="uniq_jurisdiction_area")]
        indexes = [models.Index(fields=["postal_code"])]

    def __str__(self):
        return f"{self.area_name} -> {self.police_station.name}"


class OfficerAssignment(TimeStampedModel):
    """Scopes a professional/administrative user to a station, district or province."""

    class Kind(models.TextChoices):
        POLICE_OFFICER = "POLICE_OFFICER", _("Police officer at station")
        LEGAL_OFFICER = "LEGAL_OFFICER", _("Legal reviewer for district")
        DISTRICT_ADMIN = "DISTRICT_ADMIN", _("District administrator")
        PROVINCIAL_ADMIN = "PROVINCIAL_ADMIN", _("Provincial administrator")

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="assignments")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    police_station = models.ForeignKey(PoliceStation, null=True, blank=True, on_delete=models.PROTECT,
                                       related_name="assignments")
    district = models.ForeignKey(District, null=True, blank=True, on_delete=models.PROTECT, related_name="assignments")
    province = models.ForeignKey(Province, null=True, blank=True, on_delete=models.PROTECT, related_name="assignments")
    assigned_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    valid_from = models.DateField(default=timezone.localdate)
    valid_until = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=~Q(assigned_by=F("user")), name="assignment_not_self"),
            models.CheckConstraint(
                condition=(Q(kind="POLICE_OFFICER", police_station__isnull=False)
                           | Q(kind__in=["LEGAL_OFFICER", "DISTRICT_ADMIN"], district__isnull=False)
                           | Q(kind="PROVINCIAL_ADMIN", province__isnull=False)),
                name="assignment_scope_present",
            ),
            models.UniqueConstraint(fields=["user", "kind", "police_station", "district", "province"],
                                    condition=Q(is_active=True), name="uniq_active_assignment",
                                    nulls_distinct=False),
        ]

    def __str__(self):
        scope = self.police_station or self.district or self.province
        return f"{self.user} - {self.kind} @ {scope}"

    @classmethod
    def active(cls):
        today = timezone.localdate()
        return cls.objects.filter(is_active=True, valid_from__lte=today).filter(
            Q(valid_until__isnull=True) | Q(valid_until__gte=today))


class JurisdictionPolicy(TimeStampedModel):
    """Configurable registration workflow per province (optionally overridden per district).

    The default KP policy reflects the Khyber Pakhtunkhwa Restriction of Rented Buildings (Security) Act 2014
    (written agreement s.3(1), two references s.3(3), notary attestation s.3(4), police information within
    seven days s.4(1)). Administrators must re-verify against current law before production use.
    """

    province = models.ForeignKey(Province, on_delete=models.PROTECT, related_name="policies")
    district = models.ForeignKey(District, null=True, blank=True, on_delete=models.PROTECT, related_name="policies")
    name = models.CharField(max_length=120)
    version = models.PositiveIntegerField(default=1)
    effective_from = models.DateField(default=timezone.localdate)
    is_active = models.BooleanField(default=True)
    legal_review_required = models.BooleanField(default=True)
    notary_attestation_required = models.BooleanField(default=True)
    police_registration_required = models.BooleanField(default=True)
    registration_deadline_days = models.PositiveSmallIntegerField(default=7)
    references_required = models.PositiveSmallIntegerField(default=2)
    occupant_details_required = models.BooleanField(default=True)
    occupant_details_note = models.CharField(max_length=255, blank=True)
    required_documents = models.JSONField(default=list, blank=True,
                                          help_text="List of document category codes required before submission")
    legal_basis = models.TextField(blank=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")

    class Meta:
        ordering = ["province__name", "district__name", "-version"]
        constraints = [
            models.UniqueConstraint(fields=["province", "district"], condition=Q(is_active=True),
                                    name="uniq_active_policy", nulls_distinct=False),
            models.CheckConstraint(condition=Q(registration_deadline_days__gte=1), name="policy_deadline_positive"),
        ]

    def __str__(self):
        return f"{self.name} v{self.version}"

    @classmethod
    def for_district(cls, district):
        if district is None:
            return None
        return (cls.objects.filter(is_active=True, district=district).first()
                or cls.objects.filter(is_active=True, province=district.province, district__isnull=True).first())
