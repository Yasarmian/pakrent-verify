"""Scenarios 1-3 (registration, contact verification), 21 (privileged roles), 24 (expired OTP), plus login security."""
import re
from datetime import timedelta

import pytest
from django.core import mail
from django.urls import reverse
from django.utils import timezone

from apps.accounts import services
from apps.accounts.models import OTPChallenge, User, UserRole
from apps.audit.models import SecurityEvent
from apps.core.exceptions import AuthorizationError, DomainError

PASSWORD = "Synthetic-Pass-2026!x"


def _register(client, email, account_type, **extra):
    data = {"full_name": "Test Person (fictional)", "email": email, "mobile_number": "0300-1234567",
            "account_type": account_type, "password1": PASSWORD, "password2": PASSWORD, "accept_terms": "on", **extra}
    return client.post(reverse("accounts:register"), data)


@pytest.mark.django_db
class TestRegistration:
    def test_landlord_creates_account(self, client, ref, django_capture_on_commit_callbacks):  # scenario 1
        with django_capture_on_commit_callbacks(execute=True):
            resp = _register(client, "new.landlord@example.invalid", "LANDLORD")
        assert resp.status_code == 302 and resp.url == reverse("accounts:verify_contact")
        user = User.objects.get(email="new.landlord@example.invalid")
        assert user.mobile_number == "+923001234567"
        assert user.has_role("LANDLORD")  # landlord/tenant roles are auto-approved
        assert not user.contact_verified
        assert user.password != PASSWORD and user.check_password(PASSWORD)
        assert any("verify-email" in m.body for m in mail.outbox)

    def test_tenant_creates_account(self, client, ref):  # scenario 2
        resp = _register(client, "new.tenant@example.invalid", "TENANT")
        assert resp.status_code == 302
        assert User.objects.get(email="new.tenant@example.invalid").has_role("TENANT")

    def test_professional_role_waits_for_approval(self, client, ref):
        _register(client, "pro@example.invalid", "POLICE_OFFICER", license_or_service_number="SVC-000")
        user = User.objects.get(email="pro@example.invalid")
        assert not user.has_role("POLICE_OFFICER")
        assert UserRole.objects.get(user=user, role__code="POLICE_OFFICER").status == "PENDING"

    def test_weak_password_rejected(self, client, ref):
        resp = client.post(reverse("accounts:register"), {
            "full_name": "X", "email": "weak@example.invalid", "mobile_number": "03001234567",
            "account_type": "TENANT", "password1": "password", "password2": "password", "accept_terms": "on"})
        assert resp.status_code == 200
        assert not User.objects.filter(email="weak@example.invalid").exists()

    def test_user_verifies_contact_information(self, client, ref, django_capture_on_commit_callbacks):  # scenario 3
        with django_capture_on_commit_callbacks(execute=True):
            _register(client, "contact@example.invalid", "TENANT")
        user = User.objects.get(email="contact@example.invalid")
        link = re.search(r"/accounts/verify-email/[^\s/]+/", "\n".join(m.body for m in mail.outbox)).group(0)
        assert client.get(link).status_code in (200, 302)
        _c, code = services.issue_otp(user, OTPChallenge.Purpose.MOBILE_VERIFY)
        client.post(reverse("accounts:verify_contact"), {"action": "confirm_mobile", "code": code})
        user.refresh_from_db()
        assert user.email_verified_at and user.mobile_verified_at and user.contact_verified


@pytest.mark.django_db
class TestPrivilegeEscalation:  # scenario 21
    def test_cannot_self_register_as_admin(self, client, ref):
        resp = _register(client, "evil@example.invalid", "SYSTEM_ADMIN")
        assert resp.status_code == 200  # form rejects the choice
        assert not User.objects.filter(email="evil@example.invalid").exists()

    def test_service_refuses_admin_account_type(self, ref):
        with pytest.raises(AuthorizationError):
            services.register_user(full_name="X", email="x@example.invalid", mobile_number="03001234567",
                                   password=PASSWORD, account_type="DISTRICT_ADMIN", accepted_terms=True)
        # Persistence across the rollback relies on the separate "side" connection, which the test database
        # mirrors onto the test transaction; that path is exercised in tests/test_security_events.py.

    def test_landlord_cannot_grant_roles(self, people):
        with pytest.raises(AuthorizationError):
            services.grant_role(people["landlord"], people["tenant"], "POLICE_OFFICER")

    def test_admin_cannot_grant_self(self, people):
        with pytest.raises(AuthorizationError):
            services.grant_role(people["sysadmin"], people["sysadmin"], "PROVINCIAL_ADMIN")

    def test_nobody_can_grant_system_admin(self, people):
        with pytest.raises(AuthorizationError):
            services.grant_role(people["sysadmin"], people["tenant"], "SYSTEM_ADMIN")

    def test_district_admin_cannot_grant_police(self, people):
        with pytest.raises(AuthorizationError):
            services.grant_role(people["district_admin"], people["tenant"], "POLICE_OFFICER")

    def test_admin_panel_forbidden_to_landlord(self, client, people):
        client.force_login(people["landlord"])
        assert client.get(reverse("admin_panel:users")).status_code == 403

    def test_api_register_refuses_privileged_type(self, api, ref):
        resp = api.post("/api/v1/auth/register/", {"full_name": "X", "email": "y@example.invalid",
                                                   "mobile_number": "03001234567", "password": PASSWORD,
                                                   "account_type": "SYSTEM_ADMIN", "accepted_terms": True},
                        format="json")
        assert resp.status_code == 400 and "error" in resp.json()

    def test_django_admin_requires_mfa_superuser(self, client, people):
        from django.conf import settings

        client.force_login(people["sysadmin"])  # no MFA-completed session, not superuser
        resp = client.get("/" + settings.DJANGO_ADMIN_PATH, follow=True)
        assert any("/accounts/login/" in url for url, _code in resp.redirect_chain)
        assert b"Site administration" not in resp.content


@pytest.mark.django_db
class TestOTP:
    def test_expired_otp_rejected(self, people):  # scenario 24
        user = people["tenant"]
        _c, code = services.issue_otp(user, OTPChallenge.Purpose.MOBILE_VERIFY)
        OTPChallenge.objects.filter(user=user).update(expires_at=timezone.now() - timedelta(seconds=1))
        with pytest.raises(DomainError):
            services.verify_otp(user, OTPChallenge.Purpose.MOBILE_VERIFY, code)

    def test_otp_attempt_limit(self, people):
        user = people["tenant"]
        _c, code = services.issue_otp(user, OTPChallenge.Purpose.MOBILE_VERIFY)
        wrong = "000000" if code != "000000" else "111111"
        for _ in range(5):
            with pytest.raises(DomainError):
                services.verify_otp(user, OTPChallenge.Purpose.MOBILE_VERIFY, wrong)
        with pytest.raises(DomainError):
            services.verify_otp(user, OTPChallenge.Purpose.MOBILE_VERIFY, code)  # locked after 5 attempts

    def test_otp_single_use_and_hashed(self, people):
        user = people["tenant"]
        challenge, code = services.issue_otp(user, OTPChallenge.Purpose.MOBILE_VERIFY)
        assert code not in str(OTPChallenge.objects.filter(pk=challenge.pk).values().first())
        services.verify_otp(user, OTPChallenge.Purpose.MOBILE_VERIFY, code)
        with pytest.raises(DomainError):
            services.verify_otp(user, OTPChallenge.Purpose.MOBILE_VERIFY, code)

    def test_resend_cooldown_real_vs_demo_account(self, people, settings):
        settings.OTP_DISABLE_COOLDOWN = False
        user = people["tenant"]
        user.is_demo_account = False
        user.save(update_fields=["is_demo_account"])
        services.issue_otp(user, OTPChallenge.Purpose.LOGIN_MFA)
        with pytest.raises(DomainError):  # real accounts must wait before another SMS
            services.issue_otp(user, OTPChallenge.Purpose.LOGIN_MFA)
        user.is_demo_account = True
        user.save(update_fields=["is_demo_account"])
        services.issue_otp(user, OTPChallenge.Purpose.LOGIN_MFA)  # fictional demo account: no SMS, no wait

    def test_otp_bound_to_purpose(self, people):
        user = people["tenant"]
        _c, code = services.issue_otp(user, OTPChallenge.Purpose.MOBILE_VERIFY)
        with pytest.raises(DomainError):
            services.verify_otp(user, OTPChallenge.Purpose.LOGIN_MFA, code)


@pytest.mark.django_db
class TestLogin:
    def test_lockout_after_failures(self, client, people):
        user = people["tenant"]
        user.set_password(PASSWORD)
        user.save()
        for _ in range(5):
            client.post(reverse("accounts:login"), {"email": user.email, "password": "wrong-password"})
        user.refresh_from_db()
        assert user.locked_until and user.locked_until > timezone.now()
        resp = client.post(reverse("accounts:login"), {"email": user.email, "password": PASSWORD})
        assert "_auth_user_id" not in client.session
        assert resp.status_code == 200

    def test_privileged_login_requires_mfa(self, client, people):
        officer = people["police"]
        officer.set_password(PASSWORD)
        officer.save()
        resp = client.post(reverse("accounts:login"), {"email": officer.email, "password": PASSWORD})
        assert resp.status_code == 200 and "_auth_user_id" not in client.session
        assert OTPChallenge.objects.filter(user=officer, purpose="LOGIN_MFA").exists()
        OTPChallenge.objects.filter(user=officer).update(created_at=timezone.now() - timedelta(minutes=2))
        _c, code = services.issue_otp(officer, OTPChallenge.Purpose.LOGIN_MFA)
        resp = client.post(reverse("accounts:mfa"), {"code": code})
        assert resp.status_code == 302 and client.session["_auth_user_id"] == str(officer.pk)

    def test_suspended_user_is_signed_out(self, client, people):
        client.force_login(people["tenant"])
        services.set_suspension(people["sysadmin"], people["tenant"], True, reason="test")
        resp = client.get(reverse("dashboards:home"))
        assert resp.status_code == 302

    def test_api_login_and_mfa(self, api, people):
        tenant, officer = people["tenant"], people["police"]
        for u in (tenant, officer):
            u.set_password(PASSWORD)
            u.save()
        r = api.post("/api/v1/auth/login/", {"email": tenant.email, "password": PASSWORD}, format="json")
        assert r.status_code == 200 and {"access", "refresh"} <= set(r.json())
        r = api.post("/api/v1/auth/login/", {"email": officer.email, "password": PASSWORD}, format="json")
        assert r.status_code == 202 and r.json()["mfa_required"]
        code = r.json()["demo_code"]  # demo mode + fictional account only
        r2 = api.post("/api/v1/auth/verify-otp/", {"purpose": "login_mfa", "mfa_token": r.json()["mfa_token"],
                                                    "code": code}, format="json")
        assert r2.status_code == 200 and "access" in r2.json()

    def test_api_bad_login_envelope(self, api, people):
        r = api.post("/api/v1/auth/login/", {"email": people["tenant"].email, "password": "nope"}, format="json")
        assert r.status_code == 400
        assert set(r.json()["error"]) == {"code", "message", "details"}

    def test_api_suspended_token_rejected(self, api, people):
        from tests.conftest import jwt_for

        token = jwt_for(people["tenant"])
        api.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        assert api.get("/api/v1/profile/").status_code == 200
        services.set_suspension(people["sysadmin"], people["tenant"], True, reason="test")
        assert api.get("/api/v1/profile/").status_code == 401

    def test_api_refresh_rotation_and_logout(self, api, people):
        from rest_framework_simplejwt.tokens import RefreshToken

        refresh = str(RefreshToken.for_user(people["tenant"]))
        r = api.post("/api/v1/auth/token/refresh/", {"refresh": refresh}, format="json")
        assert r.status_code == 200
        new_refresh = r.json()["refresh"]
        assert api.post("/api/v1/auth/token/refresh/", {"refresh": refresh}, format="json").status_code == 401
        api.credentials(HTTP_AUTHORIZATION=f"Bearer {r.json()['access']}")
        assert api.post("/api/v1/auth/logout/", {"refresh": new_refresh}, format="json").status_code == 204
        assert api.post("/api/v1/auth/token/refresh/", {"refresh": new_refresh}, format="json").status_code == 401

    def test_api_password_reset_does_not_enumerate(self, api, people):
        a = api.post("/api/v1/auth/password-reset/", {"email": people["tenant"].email}, format="json")
        b = api.post("/api/v1/auth/password-reset/", {"email": "nobody@example.invalid"}, format="json")
        assert a.status_code == b.status_code == 202 and a.json() == b.json()
