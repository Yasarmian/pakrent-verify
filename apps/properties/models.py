import secrets

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from apps.core.models import UUIDModel, VerificationStatus


def new_property_reference():
    return "PRV-PR-" + secrets.token_hex(4).upper()


class Property(UUIDModel):
    class Category(models.TextChoices):
        HOUSE = "HOUSE", _("Residential house")
        APARTMENT = "APARTMENT", _("Apartment")
        FLAT = "FLAT", _("Flat")
        PORTION = "PORTION", _("Residential portion")
        SHOP = "SHOP", _("Shop")
        OFFICE = "OFFICE", _("Commercial office")
        COMMERCIAL_BUILDING = "COMMERCIAL_BUILDING", _("Commercial building")
        HOSTEL = "HOSTEL", _("Hostel")
        WAREHOUSE = "WAREHOUSE", _("Warehouse")
        OTHER = "OTHER", _("Other")

    class OwnershipType(models.TextChoices):
        SOLE = "SOLE", _("Sole owner")
        JOINT = "JOINT", _("Joint ownership")
        INHERITED = "INHERITED", _("Inherited (undivided)")
        LEASEHOLD = "LEASEHOLD", _("Leaseholder / lessee")
        ATTORNEY = "ATTORNEY", _("Managed under power of attorney")
        MANAGER = "MANAGER", _("Manager on behalf of owner")

    reference = models.CharField(max_length=20, unique=True, default=new_property_reference, editable=False)
    landlord = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="properties")
    title = models.CharField(max_length=150)
    category = models.CharField(max_length=24, choices=Category.choices)
    ownership_type = models.CharField(max_length=12, choices=OwnershipType.choices, default=OwnershipType.SOLE)
    province = models.ForeignKey("jurisdictions.Province", on_delete=models.PROTECT)
    district = models.ForeignKey("jurisdictions.District", on_delete=models.PROTECT)
    tehsil = models.ForeignKey("jurisdictions.Tehsil", on_delete=models.PROTECT)
    city = models.CharField(max_length=80)
    area = models.CharField(max_length=120, help_text="Locality / mohalla / sector")
    house_number = models.CharField(max_length=40, blank=True)
    street_number = models.CharField(max_length=40, blank=True)
    complete_address = models.CharField(max_length=255)
    postal_code = models.CharField(max_length=10, blank=True)
    police_station = models.ForeignKey("jurisdictions.PoliceStation", null=True, blank=True, on_delete=models.PROTECT,
                                       related_name="properties")
    police_station_manually_set = models.BooleanField(default=False)
    ownership_document_reference = models.CharField(max_length=80, blank=True,
                                                    help_text="Fard / registry / allotment reference, if any")
    verification_status = models.CharField(max_length=40, choices=VerificationStatus.choices,
                                           default=VerificationStatus.NOT_SUBMITTED)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name_plural = "properties"
        indexes = [models.Index(fields=["landlord", "is_active"]), models.Index(fields=["district", "police_station"])]

    def __str__(self):
        return f"{self.title} ({self.reference})"

    @property
    def public_location(self):
        """Coarse location safe to show to reviewers without the full address."""
        return f"{self.area}, {self.city}"


class PropertyOwner(UUIDModel):
    """Recorded owners of a property (supports joint/inherited ownership). Not an official land record."""

    property = models.ForeignKey(Property, on_delete=models.CASCADE, related_name="owners")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    owner_name = models.CharField(max_length=150)
    share_percent = models.DecimalField(max_digits=5, decimal_places=2, default=100)
    is_primary = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(share_percent__gt=0) & Q(share_percent__lte=100), name="owner_share_range"),
            models.UniqueConstraint(fields=["property"], condition=Q(is_primary=True), name="one_primary_owner"),
        ]


class PropertyUnit(UUIDModel):
    class Occupancy(models.TextChoices):
        AVAILABLE = "AVAILABLE", _("Available")
        RESERVED = "RESERVED", _("Reserved (agreement in progress)")
        OCCUPIED = "OCCUPIED", _("Occupied")
        UNAVAILABLE = "UNAVAILABLE", _("Unavailable")

    property = models.ForeignKey(Property, on_delete=models.CASCADE, related_name="units")
    label = models.CharField(max_length=60, help_text="e.g. Ground floor, Apartment 101, Shop 2")
    floor = models.CharField(max_length=30, blank=True)
    description = models.CharField(max_length=255, blank=True)
    bedrooms = models.PositiveSmallIntegerField(null=True, blank=True)
    occupancy = models.CharField(max_length=12, choices=Occupancy.choices, default=Occupancy.AVAILABLE)
    allows_shared_tenancy = models.BooleanField(default=False, help_text="e.g. hostel rooms let to several tenants")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["property", "label"]
        constraints = [models.UniqueConstraint(fields=["property", "label"], name="uniq_unit_label")]

    def __str__(self):
        return f"{self.property.title} / {self.label}"


class PropertyVerificationRequest(UUIDModel):
    """Manual review of ownership evidence. A positive result is MANUALLY_REVIEWED, never an official
    land-record verification."""

    property = models.ForeignKey(Property, on_delete=models.CASCADE, related_name="verification_requests")
    submitted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    status = models.CharField(max_length=40, choices=VerificationStatus.choices, default=VerificationStatus.PENDING)
    assigned_reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                          related_name="property_reviews")
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(
            fields=["property"], condition=Q(status__in=["PENDING", "UNDER_REVIEW", "ADDITIONAL_INFORMATION_REQUIRED"]),
            name="one_open_property_request")]
