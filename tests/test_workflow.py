"""Scenarios 4-13, 22, 27, 28: the full tenancy workflow through the service layer, PDF and public verification."""
import io
import re
from decimal import Decimal

import pytest
from django.db import IntegrityError, transaction
from django.urls import reverse
from pypdf import PdfReader

from apps.agreements import services as ag
from apps.agreements.models import AgreementInvitation
from apps.core import scenario
from apps.core.exceptions import DomainError, TransitionError
from apps.documents.models import GeneratedDocument
from apps.registrations.models import PoliceRegistrationRequest

pytestmark = pytest.mark.django_db


def _pdf_text(doc):
    with doc.file.open("rb") as fh:
        return "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(fh.read())).pages)


class TestTenancyWorkflow:
    def test_landlord_registers_property(self, prop):  # scenario 4
        assert prop.reference.startswith("PRV-PR-")
        assert prop.units.count() == 2
        assert prop.police_station.code == "DEMO-ATD-03"  # Jinnahabad routes to the (fictional) Mirpur station
        assert prop.verification_status == "MANUALLY_REVIEWED"

    def test_create_invite_accept_confirm(self, verified, unit):  # scenarios 5-8
        landlord, tenant = verified["landlord"], verified["tenant"]
        agreement = ag.create_agreement(landlord, unit=unit, terms=scenario.default_terms())
        assert agreement.status == "DRAFT" and agreement.current_version.version_number == 1
        terms = agreement.current_version.terms
        assert (terms.monthly_rent, terms.security_deposit, terms.notice_period_days) == (
            Decimal("30000"), Decimal("60000"), 30)
        assert terms.rent_increase_percent == Decimal("10") and terms.duration_months == 12

        _party, token = ag.invite_tenant(landlord, agreement, email=tenant.email, full_name=tenant.full_name)
        invitation = AgreementInvitation.objects.get(agreement=agreement)
        assert token not in str(invitation.__dict__)  # only a hash of the token is stored
        assert tenant.notifications.filter(code="tenant_invitation").exists()  # scenario 6

        scenario.add_references(landlord, agreement)
        ag.send_for_review(landlord, agreement)
        agreement.refresh_from_db()
        version = agreement.current_version
        assert version.locked_at and re.fullmatch(r"[0-9a-f]{64}", version.content_hash)

        ag.accept_invitation(tenant, token)  # scenario 7
        ag.accept_terms(tenant, agreement)
        scenario.consent(tenant, agreement)
        scenario.consent(landlord, agreement)  # scenario 8
        agreement.refresh_from_db()
        assert agreement.status == "PARTIES_CONFIRMED"
        assert set(agreement.consents.filter(is_valid=True).values_list("content_hash", flat=True)) == {
            version.content_hash}

    def test_invitation_bound_to_invitee_email(self, verified, unit):
        agreement = ag.create_agreement(verified["landlord"], unit=unit, terms=scenario.default_terms())
        _p, token = ag.invite_tenant(verified["landlord"], agreement, email=verified["tenant"].email,
                                     full_name="T")
        with pytest.raises(DomainError):
            ag.accept_invitation(verified["tenant2"], token)

    def test_legal_and_police_processing(self, confirmed, verified):  # scenarios 9, 10
        agreement = scenario.review_and_register(confirmed, verified["landlord"], verified["legal"],
                                                 verified["police"], log=lambda *_: None)
        assert agreement.legal_status == "MANUALLY_REVIEWED"
        assert agreement.registration_status == "SIMULATED_APPROVAL"
        assert agreement.status == "ACTIVE"
        reg = PoliceRegistrationRequest.objects.get(agreement=agreement)
        assert reg.is_simulated and reg.registration_reference.startswith("SIMULATED-")
        assert reg.police_station.code == "DEMO-ATD-03"

    def test_submission_requires_legal_attestation(self, confirmed, verified):
        from apps.verification.legal import decide_legal

        ag.submit_application(verified["landlord"], confirmed)
        req = confirmed.legal_requests.get()
        decide_legal(verified["legal"], req, "START_REVIEW")
        with pytest.raises(DomainError):
            decide_legal(verified["legal"], req, "APPROVE")  # KP policy: notary attestation reference required

    def test_submission_requires_two_references(self, verified, unit):
        landlord, tenant = verified["landlord"], verified["tenant"]
        agreement = ag.create_agreement(landlord, unit=unit, terms=scenario.default_terms())
        ag.invite_tenant(landlord, agreement, email=tenant.email, full_name=tenant.full_name)
        with pytest.raises(DomainError):  # KP Act s.3(3): two references are checked before locking a version
            ag.send_for_review(landlord, agreement)
        agreement.refresh_from_db()
        assert agreement.status in ("DRAFT", "INVITATION_SENT") and agreement.current_version.locked_at is None


class TestDocuments:
    def test_pdf_generated_with_hash_and_demo_label(self, active):  # scenario 11
        doc = active.generated_documents.get(doc_type="AGREEMENT")
        with doc.file.open("rb") as fh:
            data = fh.read()
        assert data.startswith(b"%PDF")
        from apps.core.crypto import sha256_bytes

        assert sha256_bytes(data) == doc.sha256
        text = _pdf_text(doc)
        assert "DEMONSTRATION DOCUMENT" in text and "NOT AN OFFICIAL GOVERNMENT REGISTRATION CERTIFICATE" in text
        assert active.reference in text
        assert "SIMULATED" in text.upper()
        assert active.current_version.content_hash[:16] in text.replace("\n", "")
        assert doc.is_demonstration

    def test_qr_url_opens_verification_page(self, client, active):  # scenario 12
        doc = active.generated_documents.get(doc_type="AGREEMENT")
        url = re.search(r"/verify/agreement/[A-Za-z0-9_\-]{20,64}/", _pdf_text(doc).replace("\n", "")).group(0)
        resp = client.get(url)
        assert resp.status_code == 200
        body = resp.content.decode()
        assert active.reference in body and doc.sha256 in body

    def test_modified_pdf_fails_integrity_check(self, client, active):  # scenario 13
        doc = active.generated_documents.get(doc_type="AGREEMENT")
        from apps.core.crypto import sha256_bytes

        with doc.file.open("rb") as fh:
            tampered = fh.read() + b"\n% tampered"
        ok = client.post(reverse("verify:hash"), {"sha256": doc.sha256}, content_type="application/json").json()
        bad = client.post(reverse("verify:hash"), {"sha256": sha256_bytes(tampered)},
                          content_type="application/json").json()
        assert ok["match"] is True and bad["match"] is False

    def test_public_verification_hides_sensitive_data(self, client, active, verified):  # scenario 28
        from apps.documents.generation import public_status

        doc = active.generated_documents.get(doc_type="AGREEMENT")
        info = public_status(doc)
        flat = str(info)
        tenant, landlord = verified["tenant"], verified["landlord"]
        for secret in (tenant.full_name, landlord.full_name, tenant.email, landlord.email, landlord.mobile_number,
                       landlord.identity.cnic, "30000", "60,000", "House 12-B"):
            assert secret not in flat
        token_url = re.search(r"/verify/agreement/[A-Za-z0-9_\-]+/", _pdf_text(doc).replace("\n", "")).group(0)
        body = client.get(token_url).content.decode()
        for secret in (tenant.full_name, landlord.email, landlord.identity.cnic, "House 12-B"):
            assert secret not in body
        assert client.get("/verify/agreement/" + "x" * 40 + "/").status_code == 404

    def test_finalized_documents_immutable(self, active):
        doc = active.generated_documents.get(doc_type="AGREEMENT")
        with pytest.raises(Exception):
            with transaction.atomic():
                GeneratedDocument.objects.filter(pk=doc.pk).update(sha256="0" * 64)


class TestVersionIntegrity:
    def test_modified_agreement_invalidates_consent(self, verified, unit):  # scenario 22
        landlord, tenant = verified["landlord"], verified["tenant"]
        agreement = ag.create_agreement(landlord, unit=unit, terms=scenario.default_terms())
        _p, token = ag.invite_tenant(landlord, agreement, email=tenant.email, full_name=tenant.full_name)
        scenario.add_references(landlord, agreement)
        ag.send_for_review(landlord, agreement)
        ag.accept_invitation(tenant, token)
        ag.accept_terms(tenant, agreement)
        first = scenario.consent(tenant, agreement)
        agreement.refresh_from_db()
        v1 = agreement.current_version
        ag.start_revision(landlord, agreement, "Change rent")
        ag.update_terms(landlord, agreement, {"monthly_rent": Decimal("31000")})
        agreement.refresh_from_db()
        first.refresh_from_db()
        assert not first.is_valid and first.invalidated_reason
        assert agreement.current_version.version_number == 2 and agreement.current_version.previous_version == v1
        ag.send_for_review(landlord, agreement)
        agreement.refresh_from_db()
        assert agreement.current_version.content_hash != v1.content_hash
        assert v1.status == "SUPERSEDED" or agreement.versions.get(pk=v1.pk).status == "SUPERSEDED"

    def test_consent_with_stale_hash_rejected(self, verified, unit):
        from apps.consents.services import give_consent, start_consent

        landlord, tenant = verified["landlord"], verified["tenant"]
        agreement = ag.create_agreement(landlord, unit=unit, terms=scenario.default_terms())
        _p, token = ag.invite_tenant(landlord, agreement, email=tenant.email, full_name=tenant.full_name)
        scenario.add_references(landlord, agreement)
        ag.send_for_review(landlord, agreement)
        ag.accept_invitation(tenant, token)
        ag.accept_terms(tenant, agreement)
        agreement.refresh_from_db()
        ag.mark_version_viewed(tenant, agreement)
        _c, code = start_consent(tenant, agreement)
        with pytest.raises(DomainError):
            give_consent(tenant, agreement, version_id=agreement.current_version.pk, content_hash="f" * 64,
                         otp_code=code, accepted_statement=True)

    def test_landlord_cannot_modify_finalized_version(self, active, verified):  # scenario 19
        version = active.current_version
        with pytest.raises(TransitionError):
            ag.update_terms(verified["landlord"], active, {"monthly_rent": Decimal("1")})
        version.content_hash = "0" * 64
        with pytest.raises(Exception):
            version.save()
        from apps.agreements.models import AgreementTerms, AgreementVersion

        with pytest.raises(Exception):
            with transaction.atomic():  # database trigger, even bypassing the ORM's save()
                AgreementVersion.objects.filter(pk=version.pk).update(content_hash="0" * 64)
        with pytest.raises(Exception):
            with transaction.atomic():
                AgreementTerms.objects.filter(version=version).update(monthly_rent=1)


class TestSimulatedNeverOfficial:  # scenario 27
    def test_demo_mode_refuses_official_reference(self, confirmed, verified):
        from apps.registrations.services import decide_registration
        from apps.verification.legal import decide_legal

        ag.submit_application(verified["landlord"], confirmed)
        lreq = confirmed.legal_requests.get()
        decide_legal(verified["legal"], lreq, "START_REVIEW")
        decide_legal(verified["legal"], lreq, "APPROVE", legal_reference="DEMO-N-1", notary_attested=True)
        reg = confirmed.registration_requests.get()
        decide_registration(verified["police"], reg, "START_REVIEW")
        decide_registration(verified["police"], reg, "APPROVE", official_reference="KP-REAL-123")
        reg.refresh_from_db()
        assert reg.status == "SIMULATED_APPROVAL" and reg.is_simulated
        assert "KP-REAL-123" not in reg.registration_reference

    def test_manual_provider_refuses_demo_account(self, confirmed, verified, settings):
        from integrations.police.providers import ManualAuthorizedRegistrationProvider, ProviderNotAvailable

        settings.DEMO_MODE = False
        reg = PoliceRegistrationRequest(agreement=confirmed)
        with pytest.raises(ProviderNotAvailable):
            ManualAuthorizedRegistrationProvider().approval_outcome(reg, verified["police"], "REF-1")

    def test_database_constraint(self, active):
        reg = active.registration_requests.get()
        with pytest.raises(IntegrityError):
            with transaction.atomic():
                PoliceRegistrationRequest.objects.filter(pk=reg.pk).update(status="OFFICIALLY_CONFIRMED")

    def test_public_status_labels_simulation(self, active):
        from apps.documents.generation import public_status

        info = public_status(active.generated_documents.get(doc_type="AGREEMENT"))
        assert "SIMULATED" in info["registration_status"] and "not an official" in info["registration_status"]
        assert info["registration_is_simulated"] and info["is_demonstration"]
