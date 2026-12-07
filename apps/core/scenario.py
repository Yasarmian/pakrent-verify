"""End-to-end demonstration scenario (spec section 37), executed through the same service layer as the web UI
and API. Used by `manage.py run_demo_scenario` and by the integration tests. Fictional data only."""
import io
from datetime import timedelta
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from PIL import Image
from reportlab.pdfgen import canvas

from apps.accounts.models import OTPChallenge
from apps.accounts.services import issue_otp


def png_upload(name="cnic.png", color=(20, 40, 75)):
    buf = io.BytesIO()
    Image.new("RGB", (64, 40), color).save(buf, format="PNG")
    return SimpleUploadedFile(name, buf.getvalue(), content_type="image/png")


def pdf_upload(name="ownership.pdf", text="Synthetic ownership evidence - demonstration only"):
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.drawString(72, 720, text)
    c.save()
    return SimpleUploadedFile(name, buf.getvalue(), content_type="application/pdf")


def default_terms(start=None, months=12, rent="30000", deposit="60000"):
    start = start or timezone.localdate()
    end = start.replace(year=start.year + months // 12) - timedelta(days=1) if months % 12 == 0 else \
        start + timedelta(days=30 * months)
    return {"purpose": "RESIDENTIAL", "currency": "PKR", "monthly_rent": Decimal(rent),
            "security_deposit": Decimal(deposit), "advance_rent": Decimal("0"), "start_date": start, "end_date": end,
            "payment_due_day": 5, "rent_increase_percent": Decimal("10"), "rent_increase_interval_months": 12,
            "notice_period_days": 30, "utilities_responsibility": "Tenant pays electricity, gas and water bills.",
            "maintenance_responsibility": "", "usage_restrictions": "Residential use by the tenant's family only.",
            "subletting_allowed": False, "damage_responsibility": "", "termination_conditions": "",
            "additional_conditions": "Annual 10% increase applies only as mutually agreed above."}


def verify_identity(user):
    """Upload synthetic CNIC images and submit to the (mock) provider."""
    from apps.documents.services import store_document
    from apps.identities.services import submit_identity_verification

    ident = user.identity
    if ident.status in ("SIMULATED_APPROVAL", "MANUALLY_REVIEWED", "OFFICIALLY_CONFIRMED"):
        return ident
    for cat in ("CNIC_FRONT", "CNIC_BACK"):
        store_document(png_upload(), category=cat, uploaded_by=user, identity=ident)
    submit_identity_verification(user)
    ident.refresh_from_db()
    return ident


def register_property(landlord, legal, area="Jinnahabad", title="Demo House, Jinnahabad", units=None):
    from apps.documents.services import store_document
    from apps.jurisdictions.models import District
    from apps.properties.services import create_property, submit_property_verification
    from apps.verification.services import decide_property

    district = District.objects.get(code="KP-ATD")
    prop = create_property(landlord, title=title, category="HOUSE", ownership_type="SOLE",
                           province=district.province, district=district, tehsil=district.tehsils.get(name="Abbottabad"),
                           city="Abbottabad", area=area, house_number="12-B", street_number="4",
                           complete_address="House 12-B, Street 4 (fictional address)", postal_code="22010",
                           unit_labels=units or ["Ground floor", "First floor"])
    store_document(pdf_upload(), category="OWNERSHIP", uploaded_by=landlord, property=prop)
    req = submit_property_verification(landlord, prop)
    decide_property(legal, req, "START_REVIEW")
    decide_property(legal, req, "APPROVE")
    prop.refresh_from_db()
    return prop


def consent(user, agreement):
    from apps.agreements.services import mark_version_viewed
    from apps.consents.services import start_consent, give_consent

    agreement.refresh_from_db()
    mark_version_viewed(user, agreement)
    OTPChallenge.objects.filter(user=user, purpose="CONSENT").update(created_at=timezone.now() - timedelta(minutes=5))
    _challenge, code = start_consent(user, agreement)
    v = agreement.current_version
    return give_consent(user, agreement, version_id=v.pk, content_hash=v.content_hash, otp_code=code,
                        accepted_statement=True, typed_signature=user.full_name)


def add_references(landlord, agreement):
    from apps.agreements.services import add_witness

    add_witness(landlord, agreement, kind="REFERENCE", full_name="Reference One (fictional)",
                relationship="Neighbour", identity_number="00000-1111111-1", mobile="03000001111",
                notice_acknowledged=True)
    add_witness(landlord, agreement, kind="REFERENCE", full_name="Reference Two (fictional)",
                relationship="Colleague", identity_number="00000-2222222-2", mobile="03000002222",
                notice_acknowledged=True)
    add_witness(landlord, agreement, kind="OCCUPANT", full_name="Occupant (fictional)", relationship="Brother",
                age=19, notice_acknowledged=True)


def agree_and_confirm(landlord, tenant, unit, terms, *, with_correction=False, log=print):
    """Create -> invite -> review -> (optional correction + new version) -> consent. Returns agreement."""
    from apps.agreements import services as ag
    from apps.agreements.models import AgreementInvitation

    agreement = ag.create_agreement(landlord, unit=unit, terms=terms)
    log(f"Agreement {agreement.reference} created (DRAFT)")
    _party, token = ag.invite_tenant(landlord, agreement, email=tenant.email, full_name=tenant.full_name)
    add_references(landlord, agreement)
    ag.send_for_review(landlord, agreement)
    agreement.refresh_from_db()
    log(f"Version 1 locked, hash {agreement.current_version.content_hash[:16]}..., status {agreement.status}")
    ag.accept_invitation(tenant, token)
    agreement.refresh_from_db()
    log(f"Tenant accepted invitation -> {agreement.status}")
    if with_correction:
        ag.accept_terms(tenant, agreement)
        consent(landlord, agreement)
        log("Landlord confirmed version 1 electronically")
        ag.request_correction(tenant, agreement, "Please state that the annual increase is subject to mutual agreement.")
        agreement.refresh_from_db()
        log(f"Tenant requested a correction -> {agreement.status}")
        ag.start_revision(landlord, agreement, "Clarified rent increase clause")
        terms_change = {"additional_conditions": "Any annual increase above 10% requires a fresh written agreement."}
        ag.update_terms(landlord, agreement, terms_change)
        agreement.refresh_from_db()
        invalid = agreement.consents.filter(is_valid=False).count()
        log(f"Version {agreement.current_version.version_number} created; {invalid} earlier consent(s) invalidated")
        ag.send_for_review(landlord, agreement)
        agreement.refresh_from_db()
        assert AgreementInvitation.objects.filter(agreement=agreement, status="ACCEPTED").exists()
    ag.accept_terms(tenant, agreement)
    consent(tenant, agreement)
    consent(landlord, agreement)
    agreement.refresh_from_db()
    log(f"Both parties confirmed version {agreement.current_version.version_number} -> {agreement.status}")
    return agreement


def review_and_register(agreement, landlord, legal, police, log=print):
    from apps.agreements import services as ag
    from apps.registrations.services import decide_registration
    from apps.verification.legal import decide_legal

    ag.submit_application(landlord, agreement)
    agreement.refresh_from_db()
    log(f"Submitted -> {agreement.status}")
    req = agreement.legal_requests.get(version=agreement.current_version)
    decide_legal(legal, req, "START_REVIEW")
    decide_legal(legal, req, "APPROVE", legal_reference="DEMO-NOTARY-REG-0001", notary_attested=True)
    agreement.refresh_from_db()
    log(f"Legal review recorded -> {agreement.status}")
    reg = agreement.registration_requests.get(version=agreement.current_version)
    decide_registration(police, reg, "START_REVIEW")
    decide_registration(police, reg, "APPROVE")
    agreement.refresh_from_db()
    log(f"Simulated police registration recorded -> {agreement.status} ({agreement.registration_status})")
    return agreement


def run(log=print):
    from apps.agreements import lifecycle
    from apps.core.demo_data import seed_demo_accounts, seed_reference_data
    from apps.registrations.services import decide_registration

    seed_reference_data()
    _creds, u = seed_demo_accounts(reset_passwords=False)
    landlord, tenant, tenant2, legal, police = u["landlord"], u["tenant"], u["tenant2"], u["legal"], u["police"]
    for person in (landlord, tenant, tenant2):
        verify_identity(person)
    log("Identities verified with the MOCK provider (SIMULATED_APPROVAL - not NADRA)")
    prop = register_property(landlord, legal)
    log(f"Property {prop.reference} registered; routed to {prop.police_station}; ownership {prop.verification_status}")
    ground, first = prop.units.order_by("label")[1], prop.units.order_by("label")[0]

    main = agree_and_confirm(landlord, tenant, ground, default_terms(), with_correction=True, log=log)
    main = review_and_register(main, landlord, legal, police, log=log)
    doc = main.generated_documents.filter(doc_type="AGREEMENT").first()
    log(f"Final PDF generated: {doc.sha256[:16]}... (demonstration watermark: {doc.is_demonstration})")

    # Rejection + correction path on a second agreement, then termination.
    second = agree_and_confirm(landlord, tenant2, first, default_terms(rent="25000", deposit="50000"), log=log)
    from apps.agreements import services as ag
    from apps.verification.legal import decide_legal

    ag.submit_application(landlord, second)
    second.refresh_from_db()
    lreq = second.legal_requests.get()
    decide_legal(legal, lreq, "START_REVIEW")
    decide_legal(legal, lreq, "REQUEST_CORRECTION", reason="Second reference CNIC copy is illegible (demo).")
    second.refresh_from_db()
    log(f"Legal reviewer requested correction on {second.reference} -> {second.status}")
    ag.start_revision(landlord, second, "Updated reference documents")
    ag.send_for_review(landlord, second)
    ag.accept_terms(tenant2, second)
    consent(tenant2, second)
    consent(landlord, second)
    second.refresh_from_db()
    ag.submit_application(landlord, second)
    second.refresh_from_db()
    lreq = second.legal_requests.filter(status="PENDING").get()
    decide_legal(legal, lreq, "START_REVIEW")
    decide_legal(legal, lreq, "APPROVE", legal_reference="DEMO-NOTARY-REG-0002", notary_attested=True)
    reg = second.registration_requests.get()
    decide_registration(police, reg, "START_REVIEW")
    decide_registration(police, reg, "APPROVE")
    second.refresh_from_db()
    log(f"{second.reference} -> {second.status} after resubmission")
    tr = lifecycle.request_termination(tenant2, second, reason="Relocating for work (fictional).",
                                       intended_vacation_date=timezone.localdate() + timedelta(days=30))
    lifecycle.respond_termination(landlord, tr, True, "Agreed.")
    lifecycle.complete_termination(landlord, tr)
    second.refresh_from_db()
    log(f"{second.reference} terminated by mutual agreement -> {second.status}; history kept")

    rr = lifecycle.request_renewal(tenant, main, proposed_end_date=main.end_date + timedelta(days=365),
                                   proposed_monthly_rent=Decimal("33000"), notes="Renewal at 10% increase.")
    lifecycle.respond_renewal(landlord, rr, True)
    rr.refresh_from_db()
    log(f"Renewal accepted; linked renewal draft {rr.renewal_agreement.reference} created (fresh consent required)")
    return {"main": main, "terminated": second, "renewal": rr.renewal_agreement}
