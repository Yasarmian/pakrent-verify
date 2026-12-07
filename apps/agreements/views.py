"""Web views for agreements. Thin: they parse input, call services and render; all rules live in services."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from apps.accounts.forms import DocumentUploadForm
from apps.accounts.views import demo_code_visible
from apps.audit.models import AuditLog
from apps.core import authz
from apps.core.exceptions import DomainError
from apps.documents.models import DocumentCategory
from apps.documents.pdf import render_clauses
from apps.documents.services import store_document
from apps.payments.models import RentalPaymentRecord
from apps.payments.services import acknowledge_payment, outstanding_summary, record_payment

from . import lifecycle, services
from .forms import (AgreementStartForm, ConsentForm, DealerLandlordForm, InviteForm, PaymentForm, RenewalForm,
                    TermsForm, TerminationForm, WitnessForm)
from .models import AgreementStatus as S, AgreementVersion, RentalAgreement, RenewalRequest, TerminationRequest

AGREEMENT_DOC_CATEGORIES = [DocumentCategory.STAMP_PAPER, DocumentCategory.AUTHORIZATION_LETTER,
                            DocumentCategory.PREVIOUS_AGREEMENT, DocumentCategory.WITNESS_DOCUMENT,
                            DocumentCategory.OTHER]
WIZARD = [("property", _("Property")), ("landlord", _("Landlord")), ("tenants", _("Tenants")), ("terms", _("Terms")),
          ("documents", _("Documents")), ("preview", _("Preview")), ("consent", _("Consent")),
          ("legal", _("Legal review")), ("registration", _("Registration")), ("final", _("Final agreement"))]
STAGE_INDEX = {S.DRAFT: 4, S.INVITATION_SENT: 5, S.AWAITING_TENANT_REVIEW: 5, S.CORRECTION_REQUESTED: 3,
               S.AWAITING_PARTY_CONSENT: 6, S.PARTIES_CONFIRMED: 7, S.LEGAL_REVIEW_PENDING: 7,
               S.REGISTRATION_PENDING: 8, S.READY_FOR_ACTIVATION: 9, S.ACTIVE: 10, S.RENEWAL_REQUESTED: 10,
               S.TERMINATION_REQUESTED: 10, S.EXPIRED: 10, S.TERMINATED: 10, S.CANCELLED: 0}


def get_agreement(request, pk, sensitive=True):
    agreement = get_object_or_404(RentalAgreement.objects.select_related(
        "property", "unit", "landlord", "current_version", "police_station", "policy"), pk=pk)
    rel = authz.agreement_relation(request.user, agreement)
    if rel is None or (sensitive and rel not in authz.SENSITIVE_RELATIONS):
        from apps.audit import services as audit

        audit.record("agreement.access", actor=request.user, target=agreement, outcome="DENIED", request=request)
        raise Http404  # do not reveal existence
    return agreement, rel


def _wizard(agreement):
    idx = STAGE_INDEX.get(agreement.status, 0)
    return [{"key": k, "label": label, "state": "done" if i < idx else "current" if i == idx else ""}
            for i, (k, label) in enumerate(WIZARD)]


def _run(request, fn, success, *args, **kwargs):
    try:
        result = fn(*args, request=request, **kwargs)
        if success:
            messages.success(request, success)
        return result, True
    except DomainError as exc:
        messages.error(request, exc.message)
        return None, False


# ---------------------------------------------------------------- list / create
@login_required
def agreement_list(request):
    qs = authz.agreement_queryset(request.user).select_related("property", "unit", "landlord").order_by("-created_at")
    status = request.GET.get("status")
    if status in S.values:
        qs = qs.filter(status=status)
    q = (request.GET.get("q") or "").strip()
    if q:
        qs = qs.filter(Q(reference__icontains=q) | Q(property__title__icontains=q))
    from apps.agreements.models import AgreementInvitation

    invitations = AgreementInvitation.objects.filter(email=request.user.email, status="PENDING",
                                                     expires_at__gt=timezone.now()).select_related("agreement")
    return render(request, "agreements/list.html", {"agreements": qs[:200], "statuses": S.choices,
                                                    "invitations": invitations, "q": q, "status": status})


@login_required
def agreement_create(request):
    roles = request.user.approved_role_codes()
    if not roles & {"LANDLORD", "PROPERTY_DEALER"}:
        raise PermissionDenied
    is_dealer = "LANDLORD" not in roles or request.GET.get("as") == "dealer"
    dealer_form = DealerLandlordForm(request.POST or None) if is_dealer else None
    landlord = None
    if dealer_form is not None and request.method == "POST" and dealer_form.is_valid():
        landlord = dealer_form.cleaned_data["landlord"]
    start_form = AgreementStartForm(request.POST or None, user=request.user, landlord=landlord)
    if is_dealer and landlord is not None:
        start_form.fields["unit"].queryset = start_form.fields["unit"].queryset.filter(
            property=dealer_form.cleaned_data["property"])
    elif request.GET.get("property"):
        start_form.fields["unit"].initial = start_form.fields["unit"].queryset.filter(
            property_id=request.GET["property"]).values_list("pk", flat=True).first()
    terms_form = TermsForm(request.POST or None, initial={"currency": "PKR", "notice_period_days": 30,
                                                          "payment_due_day": 5, "rent_increase_interval_months": 12})
    if request.method == "POST" and start_form.is_valid() and terms_form.is_valid() and \
            (dealer_form is None or dealer_form.is_valid()):
        terms = terms_form.cleaned_data
        agreement, ok = _run(request, services.create_agreement, _("Draft agreement created."), request.user,
                             unit=start_form.cleaned_data["unit"], terms=terms, landlord=landlord,
                             language=start_form.cleaned_data["language"])
        if ok:
            return redirect("agreements:tenants", pk=agreement.pk)
    return render(request, "agreements/create.html", {"start_form": start_form, "terms_form": terms_form,
                                                      "dealer_form": dealer_form, "wizard": _wizard_new()})


def _wizard_new():
    return [{"key": k, "label": label, "state": "current" if i == 0 else ""} for i, (k, label) in enumerate(WIZARD)]


# ---------------------------------------------------------------- detail and wizard pages
@login_required
def agreement_detail(request, pk):
    agreement, rel = get_agreement(request, pk, sensitive=False)
    services.mark_version_viewed(request.user, agreement) if request.GET.get("viewed") else None
    ctx = {"agreement": agreement, "rel": rel, "wizard": _wizard(agreement),
           "sensitive": rel in authz.SENSITIVE_RELATIONS, "party": services.party_for(request.user, agreement)}
    if ctx["sensitive"]:
        ctx.update({
            "parties": agreement.parties.select_related("user", "user__identity").exclude(status="REMOVED"),
            "versions": agreement.versions.all(),
            "witnesses": agreement.witnesses.all(),
            "generated": agreement.generated_documents.select_related("version"),
            "legal_requests": agreement.legal_requests.select_related("assigned_officer").prefetch_related("decisions"),
            "registration_requests": agreement.registration_requests.select_related("police_station")
            .prefetch_related("decisions"),
            "renewals": agreement.renewal_requests.select_related("renewal_agreement", "requested_by"),
            "terminations": agreement.termination_requests.select_related("requested_by"),
            "renewal_form": RenewalForm(), "termination_form": TerminationForm(initial={"notice_date": timezone.localdate()}),
            "history": AuditLog.objects.filter(target_id=str(agreement.pk)).order_by("-id")[:40],
            "can_edit": rel in authz.EDIT_RELATIONS,
        })
    return render(request, "agreements/detail.html", ctx)


@login_required
def agreement_terms(request, pk):
    agreement, rel = get_agreement(request, pk)
    if rel not in authz.EDIT_RELATIONS:
        raise PermissionDenied
    version = agreement.current_version
    form = TermsForm(request.POST or None, instance=version.terms)
    if request.method == "POST" and form.is_valid():
        _r, ok = _run(request, services.update_terms, _("Terms saved."), request.user, agreement, form.cleaned_data)
        if ok:
            return redirect("agreements:tenants" if request.POST.get("next") == "tenants" else "agreements:preview",
                            pk=pk)
    return render(request, "agreements/terms.html", {"agreement": agreement, "form": form, "wizard": _wizard(agreement),
                                                     "locked": not agreement.is_editable or version.status != "DRAFT"})


@login_required
def agreement_tenants(request, pk):
    agreement, rel = get_agreement(request, pk)
    if rel not in authz.EDIT_RELATIONS:
        raise PermissionDenied
    invite_form, witness_form = InviteForm(), WitnessForm()
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "invite":
            invite_form = InviteForm(request.POST)
            if invite_form.is_valid():
                _r, ok = _run(request, services.invite_tenant, _("Invitation sent."), request.user, agreement,
                              **invite_form.cleaned_data)
                if ok:
                    return redirect("agreements:tenants", pk=pk)
        elif action == "witness":
            witness_form = WitnessForm(request.POST)
            if witness_form.is_valid():
                _r, ok = _run(request, services.add_witness, _("Added."), request.user, agreement,
                              **witness_form.cleaned_data)
                if ok:
                    return redirect("agreements:tenants", pk=pk)
        elif action == "remove_party":
            party = get_object_or_404(agreement.parties, pk=request.POST.get("party"))
            _run(request, services.remove_party, _("Party removed."), request.user, agreement, party)
            return redirect("agreements:tenants", pk=pk)
        elif action == "remove_witness":
            w = get_object_or_404(agreement.witnesses, pk=request.POST.get("witness"))
            _run(request, services.remove_witness, _("Removed."), request.user, agreement, w)
            return redirect("agreements:tenants", pk=pk)
    return render(request, "agreements/tenants.html", {
        "agreement": agreement, "wizard": _wizard(agreement), "invite_form": invite_form, "witness_form": witness_form,
        "parties": agreement.parties.select_related("user").exclude(status="REMOVED"),
        "witnesses": agreement.witnesses.all(), "editable": agreement.is_editable})


@login_required
def agreement_documents(request, pk):
    agreement, rel = get_agreement(request, pk)
    upload = DocumentUploadForm()
    if request.method == "POST":
        if rel not in ("landlord", "dealer", "party"):
            raise PermissionDenied
        upload = DocumentUploadForm(request.POST, request.FILES)
        category = request.POST.get("category")
        if category in AGREEMENT_DOC_CATEGORIES and upload.is_valid():
            try:
                doc = store_document(upload.cleaned_data["file"], category=category, uploaded_by=request.user,
                                     agreement=agreement, request=request)
                messages.success(request, _("Document uploaded.") if doc.scan_status == "CLEAN"
                                 else _("The file failed security checks and was quarantined."))
                return redirect("agreements:documents", pk=pk)
            except DomainError as exc:
                messages.error(request, exc.message)
        elif category not in AGREEMENT_DOC_CATEGORIES:
            messages.error(request, _("Choose a document type."))
    return render(request, "agreements/documents.html", {
        "agreement": agreement, "wizard": _wizard(agreement), "upload": upload, "rel": rel,
        "categories": [(c, DocumentCategory(c).label) for c in AGREEMENT_DOC_CATEGORIES],
        "documents": agreement.documents.filter(is_current=True).select_related("uploaded_by"),
        "generated": agreement.generated_documents.select_related("version"),
        "required": agreement.policy.required_documents if agreement.policy_id else []})


def _preview_context(agreement, version):
    if version.status == "DRAFT":
        content = services.build_content(agreement, version)
        content_hash = None
    else:
        content, content_hash = version.content, version.content_hash
    return {"content": content, "content_hash": content_hash, "clauses": render_clauses(agreement.template, content),
            "version": version}


@login_required
def agreement_preview(request, pk):
    agreement, rel = get_agreement(request, pk)
    version = agreement.current_version
    if request.GET.get("version"):
        version = get_object_or_404(agreement.versions, version_number=request.GET["version"])
    services.mark_version_viewed(request.user, agreement) if version.pk == agreement.current_version_id else None
    ctx = {"agreement": agreement, "rel": rel, "wizard": _wizard(agreement), **_preview_context(agreement, version),
           "party": services.party_for(request.user, agreement)}
    return render(request, "agreements/preview.html", ctx)


@login_required
def agreement_versions(request, pk):
    agreement, _rel = get_agreement(request, pk)
    versions = agreement.versions.select_related("created_by").prefetch_related("consents__user", "decisions")
    return render(request, "agreements/versions.html", {"agreement": agreement, "versions": versions})


# ---------------------------------------------------------------- state actions
ACTIONS = {
    "send": (services.send_for_review, _("Version locked and sent to the tenant(s) for review.")),
    "accept_terms": (services.accept_terms, _("You accepted the proposed terms. Each party now confirms electronically.")),
    "submit": (services.submit_application, _("Application submitted.")),
    "activate": (services.activate_agreement, _("Agreement activated.")),
}


@login_required
@require_POST
def agreement_action(request, pk, action):
    agreement, rel = get_agreement(request, pk)
    if action in ACTIONS:
        fn, msg = ACTIONS[action]
        _run(request, fn, msg, request.user, agreement) if action != "activate" else \
            _run(request, fn, msg, agreement, request.user)
    elif action == "revise":
        _run(request, services.start_revision, _("A new draft version was created. Earlier confirmations are no longer valid."),
             request.user, agreement, request.POST.get("summary", ""))
        return redirect("agreements:terms", pk=pk)
    elif action == "correction":
        _run(request, services.request_correction, _("Correction request sent."), request.user, agreement,
             request.POST.get("note", ""))
    elif action == "cancel":
        _run(request, services.cancel_agreement, _("Agreement cancelled."), request.user, agreement,
             request.POST.get("reason", ""))
    elif action == "renew":
        form = RenewalForm(request.POST)
        if form.is_valid():
            _run(request, lifecycle.request_renewal, _("Renewal requested."), request.user, agreement, **form.cleaned_data)
        else:
            messages.error(request, _("Check the renewal details."))
    elif action == "terminate":
        form = TerminationForm(request.POST)
        if form.is_valid():
            _run(request, lifecycle.request_termination, _("Termination request submitted."), request.user, agreement,
                 **form.cleaned_data)
        else:
            messages.error(request, _("Check the termination details."))
    elif action in ("renewal_accept", "renewal_reject", "renewal_cancel"):
        rr = get_object_or_404(RenewalRequest, pk=request.POST.get("renewal"), agreement=agreement)
        if action == "renewal_cancel":
            _run(request, lifecycle.cancel_renewal, _("Renewal request cancelled."), request.user, rr)
        else:
            res, ok = _run(request, lifecycle.respond_renewal, _("Response recorded."), request.user, rr,
                           action == "renewal_accept", request.POST.get("note", ""))
            if ok and res.renewal_agreement_id:
                return redirect("agreements:detail", pk=res.renewal_agreement_id)
    elif action in ("termination_agree", "termination_dispute", "termination_complete", "termination_cancel"):
        tr = get_object_or_404(TerminationRequest, pk=request.POST.get("termination"), agreement=agreement)
        if action == "termination_complete":
            _run(request, lifecycle.complete_termination, _("Termination completed."), request.user, tr)
        elif action == "termination_cancel":
            _run(request, lifecycle.cancel_termination, _("Termination request withdrawn."), request.user, tr)
        else:
            _run(request, lifecycle.respond_termination, _("Response recorded."), request.user, tr,
                 action == "termination_agree", request.POST.get("note", ""))
    else:
        raise Http404
    return redirect("agreements:detail", pk=pk)


@login_required
def agreement_consent(request, pk):
    from apps.consents.services import consent_statement, give_consent, start_consent

    agreement, _rel = get_agreement(request, pk)
    version = agreement.current_version
    services.mark_version_viewed(request.user, agreement)
    ctx = {"agreement": agreement, "wizard": _wizard(agreement), **_preview_context(agreement, version),
           "statement": consent_statement(agreement, version) if version.content_hash else "",
           "existing": version.consents.filter(user=request.user, is_valid=True).first()}
    form = ConsentForm(initial={"version_id": version.pk, "content_hash": version.content_hash})
    if request.method == "POST" and request.POST.get("action") == "send_code":
        try:
            _c, code = start_consent(request.user, agreement, request=request)
            ctx["code_sent"] = True
            if demo_code_visible(request.user):
                ctx["demo_code"] = code
        except DomainError as exc:
            messages.error(request, exc.message)
    elif request.method == "POST":
        form = ConsentForm(request.POST)
        ctx["code_sent"] = True
        if form.is_valid():
            d = form.cleaned_data
            try:
                record = give_consent(request.user, agreement, version_id=d["version_id"], content_hash=d["content_hash"],
                                      otp_code=d["code"], accepted_statement=d["accept"],
                                      typed_signature=d.get("typed_signature", ""),
                                      idempotency_key=request.POST.get("idempotency_key", ""), request=request)
                messages.success(request, _("Confirmed. Your consent receipt number is %(r)s.") % {"r": record.receipt_number})
                return redirect("agreements:detail", pk=pk)
            except DomainError as exc:
                messages.error(request, exc.message)
    ctx["form"] = form
    import secrets

    ctx["idempotency_key"] = secrets.token_hex(16)
    return render(request, "agreements/consent.html", ctx)


# ---------------------------------------------------------------- invitations
@login_required
def invitation(request, token):
    inv = services.peek_invitation(token)
    if inv is None:
        raise Http404
    if request.method == "POST":
        if request.POST.get("action") == "accept":
            ag, ok = _run(request, services.accept_invitation, _("You joined the agreement. Review the terms next."),
                          request.user, token)
            if ok:
                return redirect("agreements:preview", pk=ag.pk)
        else:
            _run(request, services.reject_invitation, _("Invitation declined."), request.user, token,
                 request.POST.get("note", ""))
            return redirect("agreements:list")
    email_matches = inv.email.lower() == request.user.email.lower()
    return render(request, "agreements/invitation.html", {"inv": inv, "email_matches": email_matches})


# ---------------------------------------------------------------- payments
@login_required
def agreement_payments(request, pk):
    agreement, rel = get_agreement(request, pk)
    form = PaymentForm(initial={"payment_date": timezone.localdate()})
    if request.method == "POST":
        record = get_object_or_404(RentalPaymentRecord, pk=request.POST.get("record"), agreement=agreement)
        if request.POST.get("action") == "acknowledge":
            _run(request, acknowledge_payment, _("Payment acknowledged."), request.user, record)
        else:
            form = PaymentForm(request.POST)
            if form.is_valid():
                _run(request, record_payment, _("Payment recorded."), request.user, record, **form.cleaned_data)
        return redirect("agreements:payments", pk=pk)
    return render(request, "agreements/payments.html", {
        "agreement": agreement, "rel": rel, "records": agreement.payments.all(), "form": form,
        "summary": outstanding_summary(agreement),
        "is_tenant": agreement.parties.filter(user=request.user, role__in=["TENANT", "CO_TENANT"]).exists()})
