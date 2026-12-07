"""Creation of finalised, immutable PDF artifacts with QR verification tokens.

A document is generated exactly once per (version, type, language). Calling the generator again returns the
existing artifact; it is never regenerated or silently modified (also enforced by a PostgreSQL trigger).
"""
import hashlib

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone

from apps.audit import services as audit
from apps.core.crypto import sha256_bytes
from apps.core.models import VerificationStatus as VS
from apps.notifications.services import notify_many

from .models import DocumentVerificationToken, GeneratedDocument
from .pdf import render_agreement_pdf, render_clauses, render_simple_pdf


def verify_url(token):
    return f"{settings.SITE_URL}/verify/agreement/{token}/"


def is_demonstration(agreement):
    return settings.DEMO_MODE or agreement.registration_status != VS.OFFICIALLY_CONFIRMED


def _status_label(status):
    try:
        return VS(status).label
    except ValueError:
        return status


def _create(agreement, version, doc_type, render, actor, language, request=None):
    existing = GeneratedDocument.objects.filter(version=version, doc_type=doc_type, language=language).first()
    if existing:
        return existing
    token = DocumentVerificationToken.new_token()
    data = render(verify_url(token))
    with transaction.atomic():
        doc = GeneratedDocument(agreement=agreement, version=version, doc_type=doc_type, language=language,
                                sha256=sha256_bytes(data), size_bytes=len(data),
                                generated_by=actor if getattr(actor, "is_authenticated", False) else None,
                                is_demonstration=is_demonstration(agreement))
        doc.file.save(f"{doc_type.lower()}.pdf", ContentFile(data), save=False)
        doc.save()
        DocumentVerificationToken.objects.create(document=doc, token_hash=hashlib.sha256(token.encode()).hexdigest(),
                                                 token_hint=token[:6])
    audit.record("document.pdf_generated", actor=actor, target=agreement, request=request,
                 metadata={"doc_type": doc_type, "version": version.version_number, "sha256": doc.sha256,
                           "demonstration": doc.is_demonstration})
    from apps.agreements.services import stakeholders

    notify_many(stakeholders(agreement), "document_available", {"reference": agreement.reference},
                link=f"/agreements/{agreement.pk}/documents/", dedupe_key=f"doc:{doc.pk}")
    return doc


def consent_rows(version):
    rows = []
    for c in version.consents.filter(is_valid=True).select_related("user", "party").order_by("consented_at"):
        rows.append({"name": c.user.full_name, "role": c.party.role,
                     "at": timezone.localtime(c.consented_at).strftime("%Y-%m-%d %H:%M PKT"),
                     "receipt": c.receipt_number, "method": c.get_method_display().split("+")[-1].strip()})
    return rows


def legal_rows(agreement, version):
    req = agreement.legal_requests.filter(version=version).order_by("-submitted_at").first()
    if req is None:
        return None
    return [("Status", _status_label(req.status) + " - recorded on PakRent Verify; not a notarisation by the platform"),
            ("Reviewer", req.assigned_officer.full_name if req.assigned_officer else "-"),
            ("Attestation / legal reference", req.legal_reference or "-"),
            ("Notary attestation recorded", "Yes" if req.notary_attestation_recorded else "No"),
            ("Decision date", timezone.localtime(req.decided_at).strftime("%Y-%m-%d") if req.decided_at else "-")]


def registration_rows(agreement, version):
    req = agreement.registration_requests.filter(version=version).order_by("-submitted_at").first()
    if req is None:
        return None
    kind = "SIMULATED (demonstration only - not an official police registration)" if req.is_simulated \
        else "Officially confirmed reference recorded by an authorised officer"
    return [("Status", _status_label(req.status)), ("Nature", kind),
            ("Police station", req.police_station.name + (" (demonstration data)" if req.police_station.is_demo_data else "")),
            ("Reference", req.registration_reference or "-"),
            ("Decision date", timezone.localtime(req.decided_at).strftime("%Y-%m-%d") if req.decided_at else "-")]


def finalize_agreement_documents(agreement, actor, request=None):
    version = agreement.current_version
    content = dict(version.content)
    content["_hash"] = version.content_hash
    clauses = render_clauses(agreement.template, version.content)

    def render(url):
        return render_agreement_pdf(content=content, clauses=clauses, consents=consent_rows(version),
                                    legal=legal_rows(agreement, version),
                                    registration=registration_rows(agreement, version),
                                    issue_date=timezone.localdate().isoformat(), verify_url=url,
                                    demo=is_demonstration(agreement), language=agreement.language)

    doc = _create(agreement, version, GeneratedDocument.DocType.AGREEMENT, render, actor, agreement.language, request)
    # Older versions' artifacts of this agreement are marked superseded (kept, never deleted).
    GeneratedDocument.objects.filter(agreement=agreement, status="VALID").exclude(version=version).update(
        status="SUPERSEDED", status_reason=f"Superseded by version {version.version_number}",
        status_changed_at=timezone.now())
    return doc


def generate_registration_ack(agreement, reg_request, actor, request=None):
    version = reg_request.version

    def render(url):
        rows = [("Agreement reference", agreement.reference), ("Agreement version", str(version.version_number)),
                ("Content SHA-256", version.content_hash),
                ("Police station", reg_request.police_station.name), ("Status", _status_label(reg_request.status)),
                ("Registration reference", reg_request.registration_reference or "-"),
                ("Recorded by", actor.full_name if actor else "-"),
                ("Recorded at", timezone.localtime(reg_request.decided_at or timezone.now()).strftime("%Y-%m-%d %H:%M PKT"))]
        notes = ["This acknowledgment records a decision entered on PakRent Verify."]
        if reg_request.is_simulated:
            notes.insert(0, "SIMULATED REGISTRATION: produced by the demonstration provider. It has no legal effect "
                            "and is not a police tenant acknowledgment receipt.")
        return render_simple_pdf(title="Registration Acknowledgment Record", reference=agreement.reference,
                                 version_label=f"Version {version.version_number}", rows=rows, notes=notes,
                                 verify_url=url, demo=reg_request.is_simulated or settings.DEMO_MODE)

    return _create(agreement, version, GeneratedDocument.DocType.REGISTRATION_ACK, render, actor, "en", request)


def generate_termination_ack(agreement, termination, actor, request=None):
    version = agreement.current_version

    def render(url):
        rows = [("Agreement reference", agreement.reference), ("Agreement version", str(version.version_number)),
                ("Termination status", termination.get_status_display()),
                ("Requested on", termination.notice_date.isoformat()),
                ("Intended vacation date", termination.intended_vacation_date.isoformat()),
                ("Acknowledged by other party", "Yes" if termination.acknowledged_at else "No"),
                ("Legal decision recorded", "Yes" if termination.legal_decision_note else "No"),
                ("Completed at", timezone.localtime(termination.completed_at).strftime("%Y-%m-%d %H:%M PKT")
                 if termination.completed_at else "-")]
        notes = ["This record documents the termination of the platform agreement record. It is not a court order "
                 "or an eviction decision."]
        return render_simple_pdf(title="Termination Acknowledgment", reference=agreement.reference,
                                 version_label=f"Version {version.version_number}", rows=rows, notes=notes,
                                 verify_url=url, demo=is_demonstration(agreement))

    return _create(agreement, version, GeneratedDocument.DocType.TERMINATION_ACK, render, actor, "en", request)


def lookup_token(token):
    token_hash = hashlib.sha256((token or "").encode()).hexdigest()
    return (DocumentVerificationToken.objects.select_related("document", "document__agreement", "document__version")
            .filter(token_hash=token_hash).first())


def public_status(doc):
    """Non-sensitive facts shown on the public verification page / API."""
    ag = doc.agreement
    validity = {
        "ACTIVE": "Agreement currently active", "RENEWAL_REQUESTED": "Agreement active (renewal requested)",
        "TERMINATION_REQUESTED": "Agreement active (termination requested)",
        "READY_FOR_ACTIVATION": "Agreement finalised, not yet started", "EXPIRED": "Agreement expired",
        "TERMINATED": "Agreement terminated", "CANCELLED": "Agreement cancelled",
    }.get(ag.status, "Agreement in progress")
    reg = ag.registration_status
    if reg == VS.OFFICIALLY_CONFIRMED:
        registration = "Officially confirmed (reference recorded by an authorised officer)"
    elif reg == VS.SIMULATED_APPROVAL:
        registration = "SIMULATED - demonstration only, not an official registration"
    elif reg == VS.NOT_SUBMITTED:
        registration = "Not submitted / not required"
    else:
        registration = VS(reg).label
    return {
        "agreement_reference": ag.reference,
        "document_type": doc.get_doc_type_display(),
        "document_version": doc.version.version_number,
        "issue_date": timezone.localtime(doc.created_at).date().isoformat(),
        "document_status": doc.get_status_display(),
        "document_authentic": True,
        "is_demonstration": doc.is_demonstration,
        "superseded": doc.status == "SUPERSEDED",
        "revoked": doc.status == "REVOKED",
        "current_validity": validity,
        "registration_status": registration,
        "registration_is_simulated": reg == VS.SIMULATED_APPROVAL,
        "legal_review": VS(ag.legal_status).label,
        "registered_sha256": doc.sha256,
    }
