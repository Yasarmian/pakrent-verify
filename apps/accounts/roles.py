"""Role catalogue and capability matrix (single source of truth for RBAC)."""
from django.db import models
from django.utils.translation import gettext_lazy as _


class RoleCode(models.TextChoices):
    LANDLORD = "LANDLORD", _("Landlord")
    TENANT = "TENANT", _("Tenant")
    PROPERTY_DEALER = "PROPERTY_DEALER", _("Property dealer / rental agent")
    LEGAL_OFFICER = "LEGAL_OFFICER", _("Notary / legal verification officer")
    POLICE_OFFICER = "POLICE_OFFICER", _("Police verification officer")
    DISTRICT_ADMIN = "DISTRICT_ADMIN", _("District administrator")
    PROVINCIAL_ADMIN = "PROVINCIAL_ADMIN", _("Provincial administrator")
    SYSTEM_ADMIN = "SYSTEM_ADMIN", _("System administrator")


# Roles a person may pick at self-registration.
SELF_REGISTRABLE = {RoleCode.LANDLORD, RoleCode.TENANT, RoleCode.PROPERTY_DEALER,
                    RoleCode.LEGAL_OFFICER, RoleCode.POLICE_OFFICER}
# Self-registered roles that become active immediately; others wait for approval.
AUTO_APPROVED = {RoleCode.LANDLORD, RoleCode.TENANT}
PROFESSIONAL_ROLES = {RoleCode.PROPERTY_DEALER, RoleCode.LEGAL_OFFICER, RoleCode.POLICE_OFFICER}
PRIVILEGED_ROLES = {RoleCode.LEGAL_OFFICER, RoleCode.POLICE_OFFICER, RoleCode.DISTRICT_ADMIN,
                    RoleCode.PROVINCIAL_ADMIN, RoleCode.SYSTEM_ADMIN}
ADMIN_ROLES = {RoleCode.DISTRICT_ADMIN, RoleCode.PROVINCIAL_ADMIN, RoleCode.SYSTEM_ADMIN}

# Who may grant (approve) which role. Separation of duties: nobody may grant a role to themselves
# (enforced in services and by a database check constraint).
GRANTABLE_BY = {
    RoleCode.LANDLORD: {RoleCode.SYSTEM_ADMIN},
    RoleCode.TENANT: {RoleCode.SYSTEM_ADMIN},
    RoleCode.PROPERTY_DEALER: {RoleCode.SYSTEM_ADMIN},
    RoleCode.LEGAL_OFFICER: {RoleCode.SYSTEM_ADMIN},
    RoleCode.POLICE_OFFICER: {RoleCode.SYSTEM_ADMIN},
    RoleCode.DISTRICT_ADMIN: {RoleCode.PROVINCIAL_ADMIN, RoleCode.SYSTEM_ADMIN},
    RoleCode.PROVINCIAL_ADMIN: {RoleCode.SYSTEM_ADMIN},
    RoleCode.SYSTEM_ADMIN: set(),  # only via the `create_system_admin` management command (break-glass)
}

# Capability matrix: what each role can do at all. Object-level checks live in apps/core/authz.py.
CAPABILITIES = {
    "property.create": {RoleCode.LANDLORD},
    "agreement.create": {RoleCode.LANDLORD, RoleCode.PROPERTY_DEALER},
    "agreement.party": {RoleCode.LANDLORD, RoleCode.TENANT},
    "review.identity": {RoleCode.LEGAL_OFFICER},
    "review.property": {RoleCode.LEGAL_OFFICER},
    "review.legal": {RoleCode.LEGAL_OFFICER},
    "review.police": {RoleCode.POLICE_OFFICER},
    "jurisdiction.manage_district": {RoleCode.DISTRICT_ADMIN},
    "jurisdiction.manage_province": {RoleCode.PROVINCIAL_ADMIN},
    "policy.manage": {RoleCode.PROVINCIAL_ADMIN},
    "users.manage": {RoleCode.SYSTEM_ADMIN},
    "settings.manage": {RoleCode.SYSTEM_ADMIN},
    "templates.manage": {RoleCode.SYSTEM_ADMIN, RoleCode.PROVINCIAL_ADMIN},
    "audit.view": {RoleCode.SYSTEM_ADMIN, RoleCode.DISTRICT_ADMIN},
    "security.view": {RoleCode.SYSTEM_ADMIN},
    "stats.district": {RoleCode.DISTRICT_ADMIN, RoleCode.POLICE_OFFICER},
    "stats.province": {RoleCode.PROVINCIAL_ADMIN},
    "stats.system": {RoleCode.SYSTEM_ADMIN},
}


def role_has(role_codes, capability) -> bool:
    return bool(set(role_codes) & CAPABILITIES.get(capability, set()))
