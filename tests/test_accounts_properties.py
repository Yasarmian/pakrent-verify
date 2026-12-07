"""Role administration, sessions, property management and oversight authorisation."""
import pytest
from django.utils import timezone

from apps.accounts import services
from apps.accounts.models import Role, UserRole
from apps.agreements import services as ag
from apps.core import authz, scenario
from apps.core.exceptions import AuthorizationError, DomainError, TransitionError

pytestmark = pytest.mark.django_db


class TestRoleAdministration:
    def test_professional_request_approved_with_mfa(self, people):
        tenant = people["tenant"]
        ur = services.request_role(tenant, "PROPERTY_DEALER",
                                   professional={"organization": "Fictional Estates", "license_or_service_number": "X1"})
        assert ur.status == "PENDING" and not tenant.has_role("PROPERTY_DEALER")
        with pytest.raises(AuthorizationError):
            services.decide_role_request(tenant, ur, True)  # cannot approve own request
        services.decide_role_request(people["sysadmin"], ur, True, note="Checked offline (test)")
        tenant.refresh_from_db()
        assert UserRole.objects.get(pk=ur.pk).status == "APPROVED"
        assert tenant.professional_profiles.get(kind="PROPERTY_DEALER").status == "APPROVED"
        with pytest.raises(DomainError):
            services.decide_role_request(people["sysadmin"], ur, False)  # already decided

    def test_privileged_approval_forces_mfa(self, people):
        ur = services.request_role(people["tenant2"], "LEGAL_OFFICER", professional={"license_or_service_number": "L"})
        services.decide_role_request(people["sysadmin"], ur, True)
        people["tenant2"].refresh_from_db()
        assert people["tenant2"].mfa_required

    def test_rejected_request_cannot_be_repeated(self, people):
        ur = services.request_role(people["tenant2"], "POLICE_OFFICER", professional={"license_or_service_number": "P"})
        services.decide_role_request(people["sysadmin"], ur, False, note="Not verifiable")
        with pytest.raises(DomainError):
            services.request_role(people["tenant2"], "POLICE_OFFICER")

    def test_admin_roles_not_requestable(self, people):
        with pytest.raises(AuthorizationError):
            services.request_role(people["tenant"], "PROVINCIAL_ADMIN")

    def test_grant_and_revoke(self, people):
        ur = services.grant_role(people["provincial_admin"], people["tenant2"], "DISTRICT_ADMIN")
        people["tenant2"].refresh_from_db()
        assert people["tenant2"].mfa_required and ur.status == "APPROVED"
        with pytest.raises(AuthorizationError):
            services.revoke_role(people["tenant2"], ur)
        services.revoke_role(people["provincial_admin"], ur)
        assert UserRole.objects.get(pk=ur.pk).status == "REVOKED"

    def test_suspension_rules(self, people):
        with pytest.raises(AuthorizationError):
            services.set_suspension(people["landlord"], people["tenant"], True)
        with pytest.raises(AuthorizationError):
            services.set_suspension(people["sysadmin"], people["sysadmin"], True)
        services.set_suspension(people["sysadmin"], people["tenant"], True, reason="Test")
        people["tenant"].refresh_from_db()
        assert people["tenant"].is_suspended
        services.set_suspension(people["sysadmin"], people["tenant"], False)
        people["tenant"].refresh_from_db()
        assert not people["tenant"].is_suspended

    def test_email_token(self, people):
        user = people["tenant"]
        user.email_verified_at = None
        user.save()
        token = services.make_email_token(user)
        services.confirm_email_token(token)
        user.refresh_from_db()
        assert user.email_verified_at
        with pytest.raises(DomainError):
            services.confirm_email_token("garbage-token")

    def test_revoke_all_sessions(self, client, people):
        client.force_login(people["tenant"])
        assert client.get("/dashboard/").status_code == 200
        services.revoke_all_sessions(people["tenant"])
        assert client.get("/dashboard/").status_code == 302


class TestPropertyManagement:
    def test_update_add_unit_and_reroute(self, prop, verified):
        landlord = verified["landlord"]
        with pytest.raises(AuthorizationError):
            from apps.properties.services import update_property

            update_property(verified["tenant"], prop, title="Hijack")
        from apps.properties.services import add_unit, correct_police_station, update_property
        from apps.jurisdictions.models import PoliceStation

        update_property(landlord, prop, title="Renamed house")
        prop.refresh_from_db()
        assert prop.title == "Renamed house" and prop.verification_status == "MANUALLY_REVIEWED"
        update_property(landlord, prop, area="Supply Bazaar")
        prop.refresh_from_db()
        assert prop.verification_status == "NOT_SUBMITTED"  # address change requires fresh ownership review
        add_unit(landlord, prop, label="Basement")
        with pytest.raises(DomainError):
            add_unit(landlord, prop, label="Basement")
        station = PoliceStation.objects.get(code="DEMO-ATD-01")
        with pytest.raises(AuthorizationError):
            correct_police_station(landlord, prop, station)
        correct_police_station(verified["district_admin"], prop, station)
        prop.refresh_from_db()
        assert prop.police_station == station and prop.police_station_manually_set

    def test_address_locked_while_agreement_active(self, active, verified):
        from apps.properties.services import update_property

        with pytest.raises(DomainError):
            update_property(verified["landlord"], active.property, area="Elsewhere")


class TestOversight:
    def test_relations(self, active, verified):
        rel = {k: authz.agreement_relation(verified[k], active) for k in
               ("landlord", "tenant", "tenant2", "dealer", "legal", "police", "district_admin", "sysadmin")}
        assert rel["landlord"] == "landlord" and rel["tenant"] == "party" and rel["legal"] == "legal"
        assert rel["police"] == "police" and rel["district_admin"] == "oversight"
        assert rel["tenant2"] is None and rel["dealer"] is None and rel["sysadmin"] is None
        assert not authz.can_view_sensitive(verified["district_admin"], active)
        assert authz.can_view_agreement(verified["district_admin"], active)

    def test_identity_document_visible_to_assigned_reviewers_only(self, active, verified):
        doc = verified["tenant"].identity.documents.first()
        assert authz.can_access_stored_document(verified["tenant"], doc)
        assert authz.can_access_stored_document(verified["legal"], doc)  # reviewing an agreement of this person
        assert authz.can_access_stored_document(verified["police"], doc)
        assert not authz.can_access_stored_document(verified["landlord"], doc)
        assert not authz.can_access_stored_document(verified["district_admin"], doc)


class TestAgreementBranches:
    def test_reject_invitation_and_correction_rules(self, verified, unit):
        landlord, tenant = verified["landlord"], verified["tenant"]
        agreement = ag.create_agreement(landlord, unit=unit, terms=scenario.default_terms())
        _p, token = ag.invite_tenant(landlord, agreement, email=tenant.email, full_name=tenant.full_name)
        scenario.add_references(landlord, agreement)
        ag.send_for_review(landlord, agreement)
        with pytest.raises(AuthorizationError):
            ag.reject_invitation(verified["tenant2"], token)
        with pytest.raises(AuthorizationError):
            ag.request_correction(verified["tenant2"], agreement, "x")
        ag.reject_invitation(tenant, token, "Not interested")
        agreement.refresh_from_db()
        assert agreement.status == "CORRECTION_REQUESTED"
        with pytest.raises(DomainError):
            ag.accept_invitation(tenant, token)  # already answered

    def test_witness_management(self, verified, unit):
        landlord = verified["landlord"]
        agreement = ag.create_agreement(landlord, unit=unit, terms=scenario.default_terms())
        scenario.add_references(landlord, agreement)
        w = agreement.witnesses.first()
        assert "1111111" not in str(w.__dict__.get("identity_number_masked", ""))
        with pytest.raises(AuthorizationError):
            ag.remove_witness(verified["tenant"], agreement, w)
        ag.remove_witness(landlord, agreement, w)
        assert agreement.witnesses.count() == 2
        with pytest.raises(DomainError):
            ag.add_witness(landlord, agreement, kind="REFERENCE", full_name="Bad CNIC", identity_number="123")

    def test_send_for_review_requires_tenant(self, verified, unit):
        agreement = ag.create_agreement(verified["landlord"], unit=unit, terms=scenario.default_terms())
        scenario.add_references(verified["landlord"], agreement)
        with pytest.raises(DomainError):
            ag.send_for_review(verified["landlord"], agreement)

    def test_activate_only_when_ready(self, confirmed, verified):
        with pytest.raises(TransitionError):
            ag.activate_agreement(confirmed, verified["landlord"])
        with pytest.raises(AuthorizationError):
            ag.activate_agreement(confirmed, verified["tenant"])
