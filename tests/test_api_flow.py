"""API end-to-end: property -> agreement -> invite -> accept -> consent -> submit -> decisions, with idempotency,
pagination, filtering and the standard error envelope."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.agreements.models import AgreementInvitation
from apps.core import scenario
from tests.conftest import jwt_for

pytestmark = pytest.mark.django_db


def as_user(api, user):
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {jwt_for(user)}")
    return api


def _terms():
    t = scenario.default_terms()
    return {k: (str(v) if not isinstance(v, bool) else v) for k, v in t.items() if k != "currency"}


def test_flow_after_invitation(api, verified, prop):
    """Same flow, with the invitation accepted through the service (the raw token is only ever e-mailed)."""
    from apps.agreements import services as ag

    landlord, tenant, legal, police = (verified[k] for k in ("landlord", "tenant", "legal", "police"))
    unit = prop.units.order_by("label").first()
    agreement = ag.create_agreement(landlord, unit=unit, terms=scenario.default_terms())
    _p, token = ag.invite_tenant(landlord, agreement, email=tenant.email, full_name=tenant.full_name)
    scenario.add_references(landlord, agreement)
    as_user(api, landlord)
    assert api.post(f"/api/v1/agreements/{agreement.pk}/submit/").status_code == 200

    as_user(api, tenant)
    r = api.post(f"/api/v1/agreements/{agreement.pk}/accept/", {"invitation_token": token}, format="json")
    assert r.status_code == 200 and r.json()["your_relation"] == "party"
    r = api.post(f"/api/v1/agreements/{agreement.pk}/accept/", {}, format="json")
    assert r.status_code == 200 and r.json()["status"] == "AWAITING_PARTY_CONSENT"

    for user in (tenant, landlord):
        as_user(api, user)
        api.get(f"/api/v1/agreements/{agreement.pk}/")
        ag.mark_version_viewed(user, agreement.__class__.objects.get(pk=agreement.pk))
        r = api.post(f"/api/v1/agreements/{agreement.pk}/consent/", {"action": "send_code"}, format="json")
        assert r.status_code == 202, r.json()
        body = r.json()
        assert "I have read the complete agreement" in body["statement"]
        payload = {"action": "confirm", "version_id": body["version_id"], "content_hash": body["content_hash"],
                   "code": body["demo_code"], "accept_statement": True}
        r = api.post(f"/api/v1/agreements/{agreement.pk}/consent/", payload, format="json",
                     HTTP_IDEMPOTENCY_KEY=f"consent-{user.pk}")
        assert r.status_code == 201, r.json()
        again = api.post(f"/api/v1/agreements/{agreement.pk}/consent/", payload, format="json",
                         HTTP_IDEMPOTENCY_KEY=f"consent-{user.pk}")
        assert again.json()["receipt_number"] == r.json()["receipt_number"]

    as_user(api, landlord)
    r = api.post(f"/api/v1/agreements/{agreement.pk}/submit/")
    assert r.status_code == 200 and r.json()["status"] == "LEGAL_REVIEW_PENDING"

    as_user(api, legal)
    items = api.get("/api/v1/verification/requests/?kind=legal").json()
    assert len(items) == 1
    rid = items[0]["id"]
    assert api.get(f"/api/v1/verification/requests/{rid}/").json()["content_hash"]
    r = api.post(f"/api/v1/verification/requests/{rid}/decision/", {"decision": "APPROVE"}, format="json")
    assert r.status_code == 400 and r.json()["error"]["code"]  # START_REVIEW first / attestation required
    api.post(f"/api/v1/verification/requests/{rid}/decision/", {"decision": "START_REVIEW"}, format="json")
    r = api.post(f"/api/v1/verification/requests/{rid}/decision/",
                 {"decision": "APPROVE", "legal_reference": "DEMO-N-7", "notary_attested": True}, format="json")
    assert r.status_code == 200 and r.json()["status"] == "MANUALLY_REVIEWED"

    as_user(api, police)
    reg = api.get("/api/v1/registrations/").json()["results"][0]
    r = api.post(f"/api/v1/registrations/{reg['id']}/request-correction/", {"reason": ""}, format="json")
    assert r.status_code == 400  # a reason is required
    api.post(f"/api/v1/registrations/{reg['id']}/decision/", {"decision": "START_REVIEW"}, format="json")
    r = api.post(f"/api/v1/registrations/{reg['id']}/decision/", {"decision": "APPROVE"}, format="json")
    assert r.json()["status"] == "SIMULATED_APPROVAL"

    as_user(api, tenant)
    detail = api.get(f"/api/v1/agreements/{agreement.pk}/").json()
    assert detail["status"] == "ACTIVE" and detail["registration_status"] == "SIMULATED_APPROVAL"
    assert len(api.get(f"/api/v1/agreements/{agreement.pk}/versions/").json()) == 1
    r = api.post(f"/api/v1/agreements/{agreement.pk}/terminate/",
                 {"reason": "Moving (fictional)", "intended_vacation_date": str(timezone.localdate() + timedelta(
                     days=40))}, format="json")
    assert r.status_code == 201

    token_doc = agreement.generated_documents.get(doc_type="AGREEMENT")
    assert api.get("/api/v1/verify/" + "a" * 30 + "/").status_code == 404
    notes = api.get("/api/v1/notifications/").json()
    assert notes["count"] > 0
    nid = notes["results"][0]["id"]
    assert api.post(f"/api/v1/notifications/{nid}/read/").json()["is_read"] is True
    summary = api.get("/api/v1/dashboard/summary/").json()
    assert summary["tenant"]["current_agreement"] == agreement.reference
    assert token_doc.sha256


def test_property_endpoints(api, verified):
    from apps.jurisdictions.models import District

    d = District.objects.get(code="KP-ATD")
    as_user(api, verified["landlord"])
    r = api.post("/api/v1/properties/", {
        "title": "API flat (fictional)", "category": "APARTMENT", "ownership_type": "SOLE",
        "province": d.province_id, "district": d.pk, "tehsil": d.tehsils.get(name="Abbottabad").pk,
        "city": "Abbottabad", "area": "Jinnahabad", "complete_address": "Fictional address 1",
        "unit_labels": ["Flat 1"]}, format="json")
    assert r.status_code == 201, r.json()
    pid = r.json()["id"]
    assert r.json()["police_station_name"]
    assert api.patch(f"/api/v1/properties/{pid}/", {"title": "Renamed"}, format="json").json()["title"] == "Renamed"
    assert api.post(f"/api/v1/properties/{pid}/units/", {"label": "Flat 2"}, format="json").status_code == 201
    assert len(api.get(f"/api/v1/properties/{pid}/units/").json()) == 2
    r = api.post(f"/api/v1/properties/{pid}/verification/")
    assert r.status_code == 400  # ownership evidence missing
    assert api.get("/api/v1/properties/?search=Renamed").json()["count"] == 1
    as_user(api, verified["tenant"])
    assert api.get(f"/api/v1/properties/{pid}/").status_code == 404
    assert api.post("/api/v1/properties/", {"title": "x"}, format="json").status_code == 403


def test_profile_and_errors(api, verified):
    as_user(api, verified["tenant"])
    r = api.get("/api/v1/profile/")
    assert r.status_code == 200 and verified["tenant"].identity.cnic not in str(r.json())
    assert "*" in r.json()["mobile_number"]  # masked
    r = api.patch("/api/v1/profile/", {"full_name": "Renamed Tenant (fictional)", "city": "Abbottabad"},
                  format="json")
    assert r.json()["full_name"] == "Renamed Tenant (fictional)"
    api.credentials()
    r = api.get("/api/v1/profile/")
    assert r.status_code == 401 and r.json()["error"]["code"] == "not_authenticated"
    assert api.get("/api/v1/schema/").status_code == 200


def test_dashboard_statistics_scoped(api, active, verified):
    as_user(api, verified["district_admin"])
    stats = api.get("/api/v1/dashboard/statistics/").json()
    assert stats["agreements"] >= 1 and "users" not in stats
    as_user(api, verified["sysadmin"])
    assert "users" in api.get("/api/v1/dashboard/statistics/").json()
    as_user(api, verified["tenant"])
    assert api.get("/api/v1/dashboard/statistics/").status_code == 403
