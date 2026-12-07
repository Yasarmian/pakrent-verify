from django.db import IntegrityError, transaction
from django.utils.translation import gettext as _

from apps.accounts.roles import RoleCode
from apps.audit import services as audit
from apps.core.exceptions import AuthorizationError, DomainError
from apps.core.models import POSITIVE_VERIFICATION_STATUSES, VerificationStatus as VS
from apps.documents.models import DocumentCategory
from apps.jurisdictions.services import admin_district_ids, route_police_station
from apps.notifications.services import notify

from .models import Property, PropertyOwner, PropertyUnit, PropertyVerificationRequest

ADDRESS_FIELDS = {"province", "district", "tehsil", "city", "area", "house_number", "street_number",
                  "complete_address", "postal_code"}
EDITABLE_FIELDS = ADDRESS_FIELDS | {"title", "category", "ownership_type", "ownership_document_reference"}


def _check_hierarchy(province, district, tehsil):
    if district.province_id != province.pk or tehsil.district_id != district.pk:
        raise DomainError(_("Tehsil, district and province do not match."))


@transaction.atomic
def create_property(landlord, *, unit_labels=None, request=None, **data):
    if not landlord.has_role(RoleCode.LANDLORD):
        raise AuthorizationError(_("Only landlords can register properties."))
    data = {k: v for k, v in data.items() if k in EDITABLE_FIELDS}
    _check_hierarchy(data["province"], data["district"], data["tehsil"])
    prop = Property(landlord=landlord, **data)
    prop.police_station = route_police_station(prop.tehsil, prop.area, prop.postal_code)
    prop.save()
    PropertyOwner.objects.create(property=prop, user=landlord, owner_name=landlord.full_name, is_primary=True,
                                 share_percent=100)
    labels = [lbl.strip() for lbl in (unit_labels or []) if lbl and lbl.strip()] or ["Entire property"]
    for label in dict.fromkeys(labels):
        PropertyUnit.objects.create(property=prop, label=label[:60])
    audit.record("property.registered", actor=landlord, target=prop, request=request,
                 metadata={"units": len(labels), "routed": bool(prop.police_station_id)})
    notify(landlord, "property_registered", {"reference": prop.reference}, link=f"/properties/{prop.pk}/")
    return prop


@transaction.atomic
def update_property(user, prop, request=None, **data):
    prop = Property.objects.select_for_update().get(pk=prop.pk)
    if prop.landlord_id != user.pk:
        raise AuthorizationError(_("You cannot edit this property."))
    changed = {k for k, v in data.items() if k in EDITABLE_FIELDS and getattr(prop, k) != v}
    for k in changed:
        setattr(prop, k, data[k])
    if changed & ADDRESS_FIELDS:
        _check_hierarchy(prop.province, prop.district, prop.tehsil)
        if prop.agreements.exclude(status__in=["DRAFT", "CANCELLED", "EXPIRED", "TERMINATED"]).exists():
            raise DomainError(_("The address cannot change while agreements are in progress or active."))
        if not prop.police_station_manually_set:
            prop.police_station = route_police_station(prop.tehsil, prop.area, prop.postal_code)
        if prop.verification_status in POSITIVE_VERIFICATION_STATUSES:
            prop.verification_status = VS.NOT_SUBMITTED  # ownership evidence must be reviewed again
    prop.save()
    audit.record("property.updated", actor=user, target=prop, request=request, metadata={"fields": ",".join(sorted(changed))})
    return prop


def add_unit(user, prop, *, label, floor="", description="", bedrooms=None, allows_shared_tenancy=False,
             request=None):
    if prop.landlord_id != user.pk:
        raise AuthorizationError(_("You cannot edit this property."))
    try:
        with transaction.atomic():
            unit = PropertyUnit.objects.create(property=prop, label=label.strip()[:60], floor=floor[:30],
                                               description=description[:255], bedrooms=bedrooms,
                                               allows_shared_tenancy=allows_shared_tenancy)
    except IntegrityError as exc:
        raise DomainError(_("A unit with this label already exists.")) from exc
    audit.record("property.unit_added", actor=user, target=unit, request=request)
    return unit


@transaction.atomic
def submit_property_verification(user, prop, request=None):
    from apps.verification.services import pick_legal_reviewer

    prop = Property.objects.select_for_update().get(pk=prop.pk)
    if prop.landlord_id != user.pk:
        raise AuthorizationError(_("You cannot submit this property."))
    if prop.verification_status in (VS.PENDING, VS.UNDER_REVIEW) or prop.verification_status in POSITIVE_VERIFICATION_STATUSES:
        raise DomainError(_("Ownership review has already been submitted."))
    if not prop.documents.filter(category=DocumentCategory.OWNERSHIP, is_current=True, scan_status="CLEAN").exists():
        raise DomainError(_("Upload at least one ownership document first."))
    req = PropertyVerificationRequest.objects.create(
        property=prop, submitted_by=user, assigned_reviewer=pick_legal_reviewer(prop.district, exclude_ids={user.pk}))
    prop.verification_status = VS.PENDING
    prop.save(update_fields=["verification_status", "updated_at"])
    audit.record("property.verification_submitted", actor=user, target=prop, request=request)
    return req


@transaction.atomic
def correct_police_station(admin, prop, station, request=None):
    """Manual jurisdiction correction by the district administrator responsible for the property."""
    if not admin.has_role(RoleCode.DISTRICT_ADMIN) or prop.district_id not in admin_district_ids(admin):
        raise AuthorizationError(_("Only the district administrator for this district can change routing."))
    if station.district_id != prop.district_id:
        raise DomainError(_("The police station must be in the property's district."))
    old = prop.police_station_id
    Property.objects.filter(pk=prop.pk).update(police_station=station, police_station_manually_set=True)
    audit.record("property.jurisdiction_corrected", actor=admin, target=prop, request=request,
                 metadata={"from": str(old), "to": str(station.pk)})
