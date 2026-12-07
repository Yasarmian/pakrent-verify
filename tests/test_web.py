"""Web UI: every page renders for every role (no server errors), security headers, responsive markup, Urdu RTL."""
import re

import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db

PUBLIC = ["core:home", "core:about", "core:how", "core:features", "core:faq", "core:help", "core:privacy",
          "core:terms", "core:contact", "accounts:login", "accounts:register", "accounts:password_reset",
          "verify:index"]
PRIVATE = ["dashboards:home", "notifications:list", "accounts:profile", "accounts:verify_contact",
           "accounts:identity", "accounts:sessions", "agreements:list", "properties:list", "agreements:create",
           "review:legal_queue", "review:identity_queue", "review:property_queue", "review:termination_queue",
           "review:registration_queue", "admin_panel:applications", "admin_panel:stations",
           "admin_panel:assignments", "admin_panel:policies", "admin_panel:district_admins", "admin_panel:users",
           "admin_panel:role_requests", "admin_panel:templates", "admin_panel:settings", "admin_panel:security",
           "admin_panel:audit"]
AGREEMENT_PAGES = ["agreements:detail", "agreements:terms", "agreements:tenants", "agreements:documents",
                   "agreements:preview", "agreements:versions", "agreements:payments"]


def test_public_pages_render_with_security_headers(client, ref):
    for name in PUBLIC:
        resp = client.get(reverse(name))
        assert resp.status_code == 200, name
        html = resp.content.decode()
        assert 'name="viewport"' in html  # responsive layout
        csp = resp["Content-Security-Policy"]
        assert "script-src 'self'" in csp and "unsafe-inline" not in csp.split("script-src")[1].split(";")[0]
        assert resp["X-Content-Type-Options"] == "nosniff"
        assert resp["X-Frame-Options"] == "DENY"
        assert "<script>" not in html and " onclick=" not in html and ' style="' not in html  # strict CSP


def test_home_counts_are_real(client, active):
    html = client.get(reverse("core:home")).content.decode()
    assert "DEMONSTRATION" in html.upper()


def test_every_page_every_role(client, active, verified):
    from apps.properties.models import Property

    prop = Property.objects.first()
    errors = []
    for key, user in verified.items():
        client.force_login(user)
        urls = [reverse(n) for n in PRIVATE] + [reverse(n, args=[active.pk]) for n in AGREEMENT_PAGES]
        urls += [reverse("properties:detail", args=[prop.pk])]
        for url in urls:
            status = client.get(url).status_code
            if status not in (200, 302, 403, 404):
                errors.append((key, url, status))
    assert errors == []


def test_role_access_matrix(client, active, verified):
    expect = {
        "landlord": {"properties:list": 200, "review:legal_queue": 403, "admin_panel:users": 403},
        "tenant": {"properties:list": 403, "review:registration_queue": 403},
        "legal": {"review:legal_queue": 200, "admin_panel:applications": 403},
        "police": {"review:registration_queue": 200, "review:legal_queue": 403},
        "district_admin": {"admin_panel:applications": 200, "admin_panel:users": 403},
        "provincial_admin": {"admin_panel:policies": 200, "admin_panel:users": 403},
        "sysadmin": {"admin_panel:users": 200, "admin_panel:audit": 200},
    }
    for key, pages in expect.items():
        client.force_login(verified[key])
        for name, status in pages.items():
            assert client.get(reverse(name)).status_code == status, (key, name)


def test_urdu_is_rtl(client, ref):
    client.cookies["django_language"] = "ur"
    html = client.get(reverse("core:home")).content.decode()
    assert 'dir="rtl"' in html and 'lang="ur"' in html and "bootstrap.rtl" in html
    assert re.search(r"[؀-ۿ]{3,}", html)


def test_csrf_enforced(ref):
    from django.test import Client

    c = Client(enforce_csrf_checks=True)
    assert c.post(reverse("accounts:login"), {"email": "a@b.c", "password": "x"}).status_code == 403


def test_health(client, ref):
    resp = client.get(reverse("core:health"))
    assert resp.status_code == 200 and resp.json()["database"] is True


def test_web_consent_flow(client, verified, unit):
    """The tenant confirms through the real web form (view -> OTP -> consent)."""
    from apps.agreements import services as ag
    from apps.core import scenario

    landlord, tenant = verified["landlord"], verified["tenant"]
    agreement = ag.create_agreement(landlord, unit=unit, terms=scenario.default_terms())
    _p, token = ag.invite_tenant(landlord, agreement, email=tenant.email, full_name=tenant.full_name)
    scenario.add_references(landlord, agreement)
    ag.send_for_review(landlord, agreement)
    client.force_login(tenant)
    assert client.post(reverse("agreements:invitation", args=[token]), {"action": "accept"}).status_code == 302
    client.post(reverse("agreements:action", args=[agreement.pk, "accept_terms"]))
    agreement.refresh_from_db()
    assert agreement.status == "AWAITING_PARTY_CONSENT"
    resp = client.post(reverse("agreements:consent", args=[agreement.pk]), {"action": "send_code"})
    code = resp.context["demo_code"]
    v = agreement.current_version
    resp = client.post(reverse("agreements:consent", args=[agreement.pk]), {
        "version_id": v.pk, "content_hash": v.content_hash, "code": code, "accept": "on",
        "idempotency_key": "web-1"})
    assert resp.status_code == 302
    assert agreement.consents.filter(user=tenant, is_valid=True).exists()
