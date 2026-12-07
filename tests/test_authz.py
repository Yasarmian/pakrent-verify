"""Scenarios 17, 18, 20 and object-level authorisation on web and API."""
import pytest
from django.urls import reverse

from apps.core.exceptions import AuthorizationError
from tests.conftest import jwt_for

pytestmark = pytest.mark.django_db


def _other_officer(people):
    from apps.accounts.models import Role, User, UserRole
    from apps.jurisdictions.models import OfficerAssignment, PoliceStation

    other = User.objects.create_user(email="other.police@demo.pakrent.invalid", password="Synthetic-Pass-2026!x",
                                     full_name="Other Station Officer (fictional)", is_demo_account=True)
    UserRole.objects.create(user=other, role=Role.objects.get(code="POLICE_OFFICER"), status="APPROVED")
    OfficerAssignment.objects.create(user=other, kind="POLICE_OFFICER", assigned_by=people["sysadmin"],
                                     police_station=PoliceStation.objects.get(code="DEMO-ATD-01"))
    return other


class TestPrivateDocuments:  # scenario 17
    def test_outsider_cannot_download_agreement_pdf(self, client, active, verified):
        doc = active.generated_documents.get(doc_type="AGREEMENT")
        client.force_login(verified["tenant2"])
        assert client.get(reverse("documents:generated_link", args=[doc.pk])).status_code == 404

    def test_party_can_download(self, client, active, verified):
        doc = active.generated_documents.get(doc_type="AGREEMENT")
        client.force_login(verified["tenant"])
        resp = client.get(reverse("documents:generated_link", args=[doc.pk]), follow=True)
        assert resp.status_code == 200 and resp["Content-Type"] == "application/pdf"
        assert "no-store" in resp["Cache-Control"] and "private" in resp["Cache-Control"]

    def test_download_token_is_user_bound(self, client, active, verified):
        from apps.documents.services import issue_download_token

        doc = active.generated_documents.get(doc_type="AGREEMENT")
        token = issue_download_token(verified["tenant"], doc)
        client.force_login(verified["tenant2"])
        assert client.get(reverse("documents:download", args=[token])).status_code == 404

    def test_anonymous_redirected_to_login(self, client, active):
        doc = active.generated_documents.get(doc_type="AGREEMENT")
        resp = client.get(reverse("documents:generated_link", args=[doc.pk]))
        assert resp.status_code == 302 and "/accounts/login/" in resp.url

    def test_identity_images_private(self, client, verified):
        doc = verified["tenant"].identity.documents.first()
        client.force_login(verified["landlord"])
        assert client.get(reverse("documents:stored_link", args=[doc.pk])).status_code == 404
        client.force_login(verified["tenant2"])
        assert client.get(reverse("documents:stored_link", args=[doc.pk])).status_code == 404

    def test_api_document_list_hidden_from_outsider(self, api, active, verified):
        api.credentials(HTTP_AUTHORIZATION=f"Bearer {jwt_for(verified['tenant2'])}")
        assert api.get(f"/api/v1/agreements/{active.pk}/document/").status_code == 404

    def test_api_download_works_for_party(self, api, active, verified):
        api.credentials(HTTP_AUTHORIZATION=f"Bearer {jwt_for(verified['tenant'])}")
        docs = api.get(f"/api/v1/agreements/{active.pk}/document/").json()
        assert docs and all(d["is_demonstration"] for d in docs)
        resp = api.get(docs[0]["download_url"].replace("http://testserver", ""))
        assert resp.status_code == 200
        api.credentials(HTTP_AUTHORIZATION=f"Bearer {jwt_for(verified['tenant2'])}")
        assert api.get(docs[0]["download_url"].replace("http://testserver", "")).status_code == 404


class TestTenantIsolation:  # scenario 18
    def test_web(self, client, active, verified):
        client.force_login(verified["tenant2"])
        for name in ("agreements:detail", "agreements:preview", "agreements:versions", "agreements:payments"):
            assert client.get(reverse(name, args=[active.pk])).status_code == 404
        assert active.reference not in client.get(reverse("agreements:list")).content.decode()

    def test_api(self, api, active, verified):
        api.credentials(HTTP_AUTHORIZATION=f"Bearer {jwt_for(verified['tenant2'])}")
        assert api.get(f"/api/v1/agreements/{active.pk}/").status_code == 404
        assert api.get("/api/v1/agreements/").json()["count"] == 0
        api.credentials(HTTP_AUTHORIZATION=f"Bearer {jwt_for(verified['tenant'])}")
        assert api.get(f"/api/v1/agreements/{active.pk}/").status_code == 200

    def test_dealer_without_relation(self, client, active, verified):
        client.force_login(verified["dealer"])
        assert client.get(reverse("agreements:detail", args=[active.pk])).status_code == 404

    def test_tenant_cannot_edit_terms(self, confirmed, verified):
        from apps.agreements import services as ag

        with pytest.raises(AuthorizationError):
            ag.update_terms(verified["tenant"], confirmed, {"monthly_rent": 1})


class TestPoliceJurisdiction:  # scenario 20
    def _pending(self, confirmed, verified):
        from apps.agreements import services as ag
        from apps.verification.legal import decide_legal

        ag.submit_application(verified["landlord"], confirmed)
        lreq = confirmed.legal_requests.get()
        decide_legal(verified["legal"], lreq, "START_REVIEW")
        decide_legal(verified["legal"], lreq, "APPROVE", legal_reference="DEMO-N-9", notary_attested=True)
        return confirmed.registration_requests.get()

    def test_other_station_cannot_view_or_decide(self, client, api, confirmed, verified):
        from apps.registrations.services import decide_registration

        reg = self._pending(confirmed, verified)
        other = _other_officer(verified)
        client.force_login(other)
        assert client.get(reverse("review:registration_detail", args=[reg.pk])).status_code == 404
        assert reg.agreement.reference not in client.get(reverse("review:registration_queue")).content.decode()
        with pytest.raises(AuthorizationError):
            decide_registration(other, reg, "APPROVE")
        api.credentials(HTTP_AUTHORIZATION=f"Bearer {jwt_for(other)}")
        assert api.get(f"/api/v1/registrations/{reg.pk}/").status_code == 404
        assert api.post(f"/api/v1/registrations/{reg.pk}/decision/", {"decision": "APPROVE"},
                        format="json").status_code == 404

    def test_own_station_can_decide_via_api(self, api, confirmed, verified):
        reg = self._pending(confirmed, verified)
        api.credentials(HTTP_AUTHORIZATION=f"Bearer {jwt_for(verified['police'])}")
        assert api.get("/api/v1/registrations/").json()["count"] == 1
        r = api.post(f"/api/v1/registrations/{reg.pk}/decision/", {"decision": "START_REVIEW"}, format="json")
        assert r.status_code == 200 and r.json()["status"] == "UNDER_REVIEW"
        r = api.post(f"/api/v1/registrations/{reg.pk}/decision/", {"decision": "APPROVE"}, format="json")
        assert r.status_code == 200 and r.json()["status"] == "SIMULATED_APPROVAL" and r.json()["is_simulated"]

    def test_non_police_role_forbidden(self, api, verified):
        api.credentials(HTTP_AUTHORIZATION=f"Bearer {jwt_for(verified['landlord'])}")
        assert api.get("/api/v1/registrations/").status_code == 403

    def test_legal_officer_outside_district(self, confirmed, verified):
        from apps.agreements import services as ag
        from apps.verification.legal import decide_legal

        ag.submit_application(verified["landlord"], confirmed)
        lreq = confirmed.legal_requests.get()
        with pytest.raises(AuthorizationError):
            decide_legal(verified["police"], lreq, "START_REVIEW")
