"""Object-level authorisation. Every view and API endpoint uses these helpers (no duplicated rules).

Principles: parties see their own records; reviewers see only what is assigned/routed to them while it is
relevant; administrators see aggregate or masked operational data, not citizens' identity documents.
"""
from django.db.models import Q

from apps.accounts.roles import RoleCode
from apps.jurisdictions.services import admin_district_ids, district_ids_for, station_ids_for


def _roles(user):
    return user.approved_role_codes() if user.is_authenticated else set()


# ---------------------------------------------------------------- agreements
def agreement_queryset(user):
    from apps.agreements.models import RentalAgreement

    if not user.is_authenticated:
        return RentalAgreement.objects.none()
    roles = _roles(user)
    q = Q(landlord=user) | Q(parties__user=user, parties__status__in=["INVITED", "ACCEPTED"])
    if RoleCode.PROPERTY_DEALER in roles:
        q |= Q(prepared_by_dealer=user)
    if RoleCode.LEGAL_OFFICER in roles:
        q |= Q(legal_requests__assigned_officer=user)
    if RoleCode.POLICE_OFFICER in roles:
        stations = station_ids_for(user)
        if stations:
            q |= Q(registration_requests__police_station_id__in=stations)
    if roles & {RoleCode.DISTRICT_ADMIN, RoleCode.PROVINCIAL_ADMIN}:
        districts = admin_district_ids(user)
        if districts:
            q |= Q(property__district_id__in=districts) & ~Q(status="DRAFT")
    return RentalAgreement.objects.filter(q).distinct()


def agreement_relation(user, agreement):
    """Return the strongest relation the user has to the agreement, or None."""
    if not user.is_authenticated:
        return None
    if agreement.landlord_id == user.pk:
        return "landlord"
    if agreement.parties.filter(user=user, status__in=["INVITED", "ACCEPTED"]).exists():
        return "party"
    roles = _roles(user)
    if RoleCode.PROPERTY_DEALER in roles and agreement.prepared_by_dealer_id == user.pk:
        return "dealer"
    if RoleCode.LEGAL_OFFICER in roles and agreement.legal_requests.filter(assigned_officer=user).exists():
        return "legal"
    if RoleCode.POLICE_OFFICER in roles and agreement.registration_requests.filter(
            police_station_id__in=station_ids_for(user)).exists():
        return "police"
    if roles & {RoleCode.DISTRICT_ADMIN, RoleCode.PROVINCIAL_ADMIN} and agreement.status != "DRAFT" and \
            agreement.property.district_id in admin_district_ids(user):
        return "oversight"
    return None


SENSITIVE_RELATIONS = {"landlord", "party", "dealer", "legal", "police"}
EDIT_RELATIONS = {"landlord", "dealer"}


def can_view_agreement(user, agreement):
    return agreement_relation(user, agreement) is not None


def can_view_sensitive(user, agreement):
    return agreement_relation(user, agreement) in SENSITIVE_RELATIONS


def can_edit_agreement(user, agreement):
    return agreement_relation(user, agreement) in EDIT_RELATIONS


# ---------------------------------------------------------------- properties
def property_queryset(user):
    from apps.properties.models import Property

    if not user.is_authenticated:
        return Property.objects.none()
    roles = _roles(user)
    q = Q(landlord=user)
    if RoleCode.LEGAL_OFFICER in roles:
        q |= Q(verification_requests__assigned_reviewer=user)
    return Property.objects.filter(q).distinct()


def can_manage_property(user, prop):
    return user.is_authenticated and prop.landlord_id == user.pk


# ---------------------------------------------------------------- documents
def can_access_stored_document(user, doc):
    if not user.is_authenticated or doc.deleted_at:
        return False
    if doc.uploaded_by_id == user.pk:
        return True
    roles = _roles(user)
    if doc.identity_id:
        if doc.identity.user_id == user.pk:
            return True
        if RoleCode.LEGAL_OFFICER in roles and doc.identity.requests.filter(assigned_reviewer=user).exists():
            return True
        # Reviewers of an agreement in which this person is a party may inspect identity documents.
        from apps.agreements.models import RentalAgreement

        person = doc.identity.user_id
        agreements = RentalAgreement.objects.filter(Q(landlord_id=person) | Q(parties__user_id=person)).distinct()
        return any(agreement_relation(user, a) in {"legal", "police"} for a in agreements)
    if doc.property_id:
        if doc.property.landlord_id == user.pk:
            return True
        if doc.property.verification_requests.filter(assigned_reviewer=user).exists():
            return True
        return any(agreement_relation(user, a) in {"legal", "police"} for a in doc.property.agreements.all())
    if doc.agreement_id:
        return can_view_sensitive(user, doc.agreement)
    if doc.legal_request_id:
        return can_view_sensitive(user, doc.legal_request.agreement)
    if doc.termination_request_id:
        return can_view_sensitive(user, doc.termination_request.agreement)
    if doc.professional_profile_id:
        return RoleCode.SYSTEM_ADMIN in roles  # professional credentials are reviewed by system administrators
    return False


def can_access_generated_document(user, gdoc):
    return can_view_sensitive(user, gdoc.agreement)


# ---------------------------------------------------------------- reviewer scopes
def legal_officer_districts(user):
    return district_ids_for(user, "LEGAL_OFFICER")
