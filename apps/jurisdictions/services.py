from django.db.models import Q

from .models import Jurisdiction, OfficerAssignment, PoliceStation


def route_police_station(tehsil, area_name, postal_code=""):
    """Automatic routing: match locality name (case-insensitive) within the tehsil, then postal code,
    then the tehsil's only station. Returns None when ambiguous so an administrator corrects it manually."""
    if tehsil is None:
        return None
    qs = Jurisdiction.objects.filter(tehsil=tehsil, is_active=True).select_related("police_station")
    if area_name:
        match = qs.filter(area_name__iexact=area_name.strip()).first()
        if match:
            return match.police_station
    if postal_code:
        stations = {j.police_station for j in qs.filter(postal_code=postal_code.strip())}
        if len(stations) == 1:
            return stations.pop()
    stations = list(PoliceStation.objects.filter(tehsil=tehsil, is_active=True)[:2])
    return stations[0] if len(stations) == 1 else None


def station_ids_for(user):
    return set(OfficerAssignment.active().filter(user=user, kind="POLICE_OFFICER")
               .values_list("police_station_id", flat=True))


def district_ids_for(user, kind):
    return set(OfficerAssignment.active().filter(user=user, kind=kind).values_list("district_id", flat=True))


def province_ids_for(user):
    return set(OfficerAssignment.active().filter(user=user, kind="PROVINCIAL_ADMIN")
               .values_list("province_id", flat=True))


def admin_district_ids(user):
    """District ids a district/provincial administrator may oversee."""
    from .models import District

    ids = district_ids_for(user, "DISTRICT_ADMIN")
    provs = province_ids_for(user)
    if provs:
        ids |= set(District.objects.filter(province_id__in=provs).values_list("id", flat=True))
    return ids


def legal_reviewers_for_district(district):
    return OfficerAssignment.active().filter(kind="LEGAL_OFFICER", district=district,
                                             user__is_active=True, user__is_suspended=False).filter(
        Q(user__user_roles__role__code="LEGAL_OFFICER", user__user_roles__status="APPROVED"))
