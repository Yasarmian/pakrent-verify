"""Unit and integration tests for the remaining service rules: identity review, payments, legal decisions,
renewal/termination branches, validators, crypto and providers."""
from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.agreements import lifecycle, services as ag
from apps.core import scenario
from apps.core.exceptions import AuthorizationError, DomainError, TransitionError

pytestmark = pytest.mark.django_db


# ---------------------------------------------------------------- validators / crypto / providers
class TestValidators:
    def test_cnic(self):
        from django.core.exceptions import ValidationError

        from apps.core.validators import is_synthetic_cnic, mask_cnic, normalize_cnic

        assert normalize_cnic("0000012345671") == "00000-1234567-1"
        assert mask_cnic("00000-1234567-1").endswith("-1") and "1234567" not in mask_cnic("00000-1234567-1")
        assert is_synthetic_cnic("00000-1234567-1") and not is_synthetic_cnic("35202-1234567-1")
        for bad in ("123", "abcde-1234567-1", "00000-123456-1"):
            with pytest.raises((ValidationError, DomainError, ValueError)):
                normalize_cnic(bad)

    def test_mobile(self):
        from apps.core.validators import mask_mobile, normalize_pk_mobile

        for raw in ("0300-1234567", "+92 300 1234567", "923001234567", "3001234567"):
            assert normalize_pk_mobile(raw) == "+923001234567"
        assert "1234567" not in mask_mobile("+923001234567")
        with pytest.raises(Exception):
            normalize_pk_mobile("021-1234567")

    def test_encryption_round_trip_and_keyed_hash(self):
        from apps.core.crypto import decrypt_str, encrypt_str, keyed_hash

        token = encrypt_str("00000-1234567-1")
        assert "1234567" not in token and decrypt_str(token) == "00000-1234567-1"
        assert keyed_hash("x", "a") != keyed_hash("x", "b") and len(keyed_hash("x", "a")) == 64

    def test_cnic_encrypted_at_rest(self, people):
        from django.db import connection

        ident = people["tenant"].identity
        with connection.cursor() as cur:
            cur.execute("SELECT * FROM identities_identityrecord WHERE id=%s", [ident.pk])
            raw = " ".join(str(v) for v in cur.fetchone())
        assert ident.cnic not in raw and ident.cnic.split("-")[1] not in raw

    def test_nadra_provider_disabled(self):
        from integrations.identity.providers import AuthorizedNadraVerificationProvider, ProviderNotAvailable

        with pytest.raises(ProviderNotAvailable):
            AuthorizedNadraVerificationProvider().submit(None)

    def test_mock_provider_inactive_outside_demo(self, settings):
        from integrations.identity.providers import get_identity_provider
        from integrations.police.providers import get_police_provider

        settings.DEMO_MODE = False
        assert get_identity_provider("mock").code == "manual"
        settings.DEMO_MODE = True
        assert get_police_provider("manual").code == "mock"


# ---------------------------------------------------------------- identity review
class TestIdentityReview:
    def _real_like_identity(self, people):
        from apps.identities.services import save_identity

        user = people["tenant2"]
        # Not a synthetic 00000- number, so the mock provider falls back to manual review. (Fictional value.)
        save_identity(user, document_type="CNIC", identity_number="12345-0000000-1",
                      name_on_document=user.full_name)
        return user

    def test_manual_review_path(self, people):
        from apps.identities.models import IdentityVerificationRequest
        from apps.verification.services import decide_identity

        user = self._real_like_identity(people)
        ident = scenario.verify_identity(user)
        assert ident.status == "PENDING"
        req = IdentityVerificationRequest.objects.get(identity=ident)
        with pytest.raises(DomainError):
            decide_identity(people["legal"], req, "REJECT", "")  # reason required
        decide_identity(people["legal"], req, "START_REVIEW")
        decide_identity(people["legal"], req, "REQUEST_CORRECTION", "Back image is blurred (test)")
        ident.refresh_from_db()
        assert ident.status == "ADDITIONAL_INFORMATION_REQUIRED" and ident.rejection_reason
        assert ident.verified_at is None

    def test_reviewer_cannot_review_self(self, people):
        from apps.identities.models import IdentityVerificationRequest
        from apps.identities.services import save_identity
        from apps.verification.services import decide_identity

        legal = people["legal"]
        save_identity(legal, document_type="CNIC", identity_number="12345-0000000-2", name_on_document="L")
        scenario.verify_identity(legal)
        req = IdentityVerificationRequest.objects.get(identity__user=legal)
        with pytest.raises(AuthorizationError):
            decide_identity(legal, req, "START_REVIEW")

    def test_submit_requires_documents_and_contact(self, people):
        from apps.identities.services import submit_identity_verification

        with pytest.raises(DomainError):
            submit_identity_verification(people["tenant"])  # no CNIC images uploaded yet
        people["tenant"].mobile_verified_at = None
        people["tenant"].save()
        with pytest.raises(DomainError):
            submit_identity_verification(people["tenant"])

    def test_duplicate_identity_number_refused(self, people):
        from apps.identities.services import save_identity

        with pytest.raises(DomainError):
            save_identity(people["tenant2"], document_type="CNIC", identity_number=people["tenant"].identity.cnic,
                          name_on_document="dup")

    def test_property_review_reject(self, verified):
        from apps.documents.services import store_document
        from apps.jurisdictions.models import District
        from apps.properties.services import create_property, submit_property_verification
        from apps.verification.services import decide_property

        d = District.objects.get(code="KP-ATD")
        landlord = verified["landlord"]
        p = create_property(landlord, title="Reject me", category="HOUSE", ownership_type="SOLE",
                            province=d.province, district=d, tehsil=d.tehsils.first(), city="Abbottabad",
                            area="Unmapped Area", complete_address="Fictional", unit_labels=["Main"])
        assert p.police_station is None or p.police_station.district_id == d.pk
        with pytest.raises(DomainError):
            submit_property_verification(landlord, p)
        store_document(scenario.pdf_upload(), category="OWNERSHIP", uploaded_by=landlord, property=p)
        req = submit_property_verification(landlord, p)
        decide_property(verified["legal"], req, "START_REVIEW")
        decide_property(verified["legal"], req, "REJECT", "Document does not match (test)")
        p.refresh_from_db()
        assert p.verification_status == "REJECTED"


# ---------------------------------------------------------------- payments
class TestPayments:
    def test_schedule_with_annual_increase(self, active):
        rows = list(active.payments.order_by("period_start"))
        assert len(rows) == 12 and rows[0].amount_due == Decimal("30000.00")
        from apps.payments.services import generate_schedule

        assert generate_schedule(active) == 12 and active.payments.count() == 12  # idempotent

    def test_record_and_acknowledge(self, active, verified):
        from apps.payments.services import acknowledge_payment, outstanding_summary, record_payment

        rec = active.payments.order_by("period_start").first()
        with pytest.raises(AuthorizationError):
            record_payment(verified["tenant"], rec, amount_received=30000, payment_date=timezone.localdate(),
                           method="CASH")
        with pytest.raises(DomainError):
            record_payment(verified["landlord"], rec, amount_received=-1, payment_date=timezone.localdate(),
                           method="CASH")
        with pytest.raises(DomainError):
            record_payment(verified["landlord"], rec, amount_received=1, payment_date=timezone.localdate() +
                           timedelta(days=3), method="CASH")
        with pytest.raises(DomainError):
            acknowledge_payment(verified["tenant"], rec)  # nothing recorded yet
        record_payment(verified["landlord"], rec, amount_received=30000, payment_date=timezone.localdate(),
                       method="BANK_TRANSFER", receipt_reference="TEST-1")
        rec.refresh_from_db()
        assert rec.status == "PAID"
        with pytest.raises(AuthorizationError):
            acknowledge_payment(verified["tenant2"], rec)
        acknowledge_payment(verified["tenant"], rec)
        summary = outstanding_summary(active)
        assert summary["outstanding"] >= 0


# ---------------------------------------------------------------- legal & lifecycle branches
class TestLegalAndLifecycle:
    def _submitted(self, confirmed, verified):
        ag.submit_application(verified["landlord"], confirmed)
        req = confirmed.legal_requests.get()
        return req

    def test_legal_reject_returns_for_correction(self, confirmed, verified):
        from apps.verification.legal import decide_legal

        req = self._submitted(confirmed, verified)
        decide_legal(verified["legal"], req, "START_REVIEW")
        decide_legal(verified["legal"], req, "REJECT", reason="Missing attestation (test)")
        confirmed.refresh_from_db()
        assert confirmed.legal_status == "REJECTED" and confirmed.status == "CORRECTION_REQUESTED"
        with pytest.raises(TransitionError):
            decide_legal(verified["legal"], req, "APPROVE", legal_reference="X", notary_attested=True)

    def test_party_cannot_be_their_own_legal_reviewer(self, confirmed, verified):
        from apps.verification.legal import decide_legal

        req = self._submitted(confirmed, verified)
        with pytest.raises(AuthorizationError):
            decide_legal(verified["tenant"], req, "START_REVIEW")

    def test_disputed_termination_decided_by_legal(self, active, verified):
        from apps.verification.legal import decide_disputed_termination

        tr = lifecycle.request_termination(verified["landlord"], active, reason="Breach (fictional)",
                                           intended_vacation_date=active.start_date + timedelta(days=45))
        lifecycle.respond_termination(verified["tenant"], tr, False, "Disagree")
        tr.refresh_from_db()
        with pytest.raises(DomainError):
            decide_disputed_termination(verified["legal"], tr, True, "")
        with pytest.raises(AuthorizationError):
            decide_disputed_termination(verified["police"], tr, True, "x")
        decide_disputed_termination(verified["legal"], tr, False, "Insufficient grounds (test)")
        active.refresh_from_db()
        tr.refresh_from_db()
        assert active.status == "ACTIVE" and tr.status == "CANCELLED"

    def test_termination_withdrawn(self, active, verified):
        tr = lifecycle.request_termination(verified["tenant"], active, reason="Changed mind (fictional)",
                                           intended_vacation_date=active.start_date + timedelta(days=45))
        with pytest.raises(AuthorizationError):
            lifecycle.cancel_termination(verified["landlord"], tr)
        lifecycle.cancel_termination(verified["tenant"], tr)
        active.refresh_from_db()
        assert active.status == "ACTIVE"

    def test_termination_dates_validated(self, active, verified):
        with pytest.raises(DomainError):
            lifecycle.request_termination(verified["tenant"], active, reason="Backdated",
                                          intended_vacation_date=timezone.localdate() - timedelta(days=3))
        with pytest.raises(DomainError):
            lifecycle.request_termination(verified["tenant"], active, reason=" ",
                                          intended_vacation_date=timezone.localdate() + timedelta(days=40))

    def test_renewal_declined_and_cancelled(self, active, verified):
        rr = lifecycle.request_renewal(verified["tenant"], active, proposed_end_date=active.end_date + timedelta(
            days=200), proposed_monthly_rent=Decimal("31000"))
        with pytest.raises(DomainError):
            lifecycle.request_renewal(verified["tenant"], active, proposed_end_date=active.end_date + timedelta(
                days=200), proposed_monthly_rent=Decimal("31000"))
        with pytest.raises(AuthorizationError):
            lifecycle.respond_renewal(verified["tenant"], rr, True)  # requester cannot answer own request
        lifecycle.respond_renewal(verified["landlord"], rr, False, "Not this year")
        rr.refresh_from_db()
        active.refresh_from_db()
        assert rr.status == "REJECTED" and active.status == "ACTIVE"
        rr2 = lifecycle.request_renewal(verified["landlord"], active, proposed_end_date=active.end_date +
                                        timedelta(days=100), proposed_monthly_rent=Decimal("32000"))
        lifecycle.cancel_renewal(verified["landlord"], rr2)
        rr2.refresh_from_db()
        assert rr2.status == "CANCELLED"

    def test_renewal_activation_expires_original(self, active, verified):
        rr = lifecycle.request_renewal(verified["tenant"], active, proposed_end_date=active.end_date + timedelta(
            days=365), proposed_monthly_rent=Decimal("33000"))
        lifecycle.respond_renewal(verified["landlord"], rr, True)
        rr.refresh_from_db()
        renewal = rr.renewal_agreement
        ag.send_for_review(verified["landlord"], renewal)
        ag.accept_terms(verified["tenant"], renewal)
        scenario.consent(verified["tenant"], renewal)
        scenario.consent(verified["landlord"], renewal)
        renewal = scenario.review_and_register(renewal, verified["landlord"], verified["legal"], verified["police"],
                                               log=lambda *_: None)
        assert renewal.status == "READY_FOR_ACTIVATION"  # starts the day after the original ends
        from apps.agreements.jobs import run_all

        run_all(renewal.start_date)
        renewal.refresh_from_db()
        active.refresh_from_db()
        assert renewal.status == "ACTIVE" and active.status == "EXPIRED"

    def test_cancel_and_remove_party(self, verified, unit):
        landlord, tenant = verified["landlord"], verified["tenant"]
        agreement = ag.create_agreement(landlord, unit=unit, terms=scenario.default_terms())
        party, _t = ag.invite_tenant(landlord, agreement, email=tenant.email, full_name=tenant.full_name)
        with pytest.raises(AuthorizationError):
            ag.remove_party(tenant, agreement, party)
        ag.remove_party(landlord, agreement, party)
        party.refresh_from_db()
        assert party.status == "REMOVED"
        ag.cancel_agreement(landlord, agreement, reason="Test cancellation")
        agreement.refresh_from_db()
        assert agreement.status == "CANCELLED"
        with pytest.raises(TransitionError):
            ag.update_terms(landlord, agreement, {"monthly_rent": Decimal("1")})

    def test_dealer_prepares_for_landlord(self, verified, unit):
        dealer, landlord = verified["dealer"], verified["landlord"]
        agreement = ag.create_agreement(dealer, unit=unit, terms=scenario.default_terms(), landlord=landlord)
        assert agreement.prepared_by_dealer == dealer and agreement.landlord == landlord
        with pytest.raises(AuthorizationError):
            ag.create_agreement(verified["tenant"], unit=unit, terms=scenario.default_terms(), landlord=landlord)

    def test_invalid_terms_rejected(self, verified, unit):
        bad = scenario.default_terms()
        bad["end_date"] = bad["start_date"] - timedelta(days=1)
        with pytest.raises(Exception):
            ag.create_agreement(verified["landlord"], unit=unit, terms=bad)
        bad = scenario.default_terms(rent="0")
        with pytest.raises(Exception):
            ag.create_agreement(verified["landlord"], unit=unit, terms=bad)
