"""Reviewer workspaces: legal officers (legal, identity, ownership, disputed terminations) and police officers."""
from django import forms
from django.contrib import messages
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _, gettext_lazy as _l

from apps.agreements.models import TerminationRequest
from apps.core.decorators import role_required
from apps.core.exceptions import DomainError
from apps.documents.pdf import render_clauses
from apps.identities.models import IdentityVerificationRequest
from apps.jurisdictions.services import district_ids_for, station_ids_for
from apps.properties.models import PropertyVerificationRequest
from apps.registrations.models import PoliceRegistrationRequest
from apps.registrations.services import decide_registration

from . import legal as legal_services
from .models import LegalVerificationRequest, VerificationDecision
from .services import OPEN, decide_identity, decide_property

FC = {"class": "form-control"}


class DecisionForm(forms.Form):
    decision = forms.ChoiceField(label=_l("Decision"), choices=VerificationDecision.Decision.choices,
                                 widget=forms.Select(attrs={"class": "form-select"}))
    reason = forms.CharField(label=_l("Reason / notes (required for rejection or correction)"), required=False,
                             widget=forms.Textarea(attrs={**FC, "rows": 3}))


class LegalDecisionForm(DecisionForm):
    legal_reference = forms.CharField(label=_l("Notary / attestation reference"), required=False,
                                      widget=forms.TextInput(attrs=FC))
    notary_attested = forms.BooleanField(
        label=_l("I confirm the agreement was attested by a Notary Public outside this platform"), required=False,
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}))


class PoliceDecisionForm(DecisionForm):
    official_reference = forms.CharField(
        label=_l("Official registration reference (authorised integrations only; leave empty in demo mode)"),
        required=False, widget=forms.TextInput(attrs=FC))


def _filter(qs, request):
    state = request.GET.get("state", "open")
    if state == "open":
        qs = qs.filter(status__in=OPEN)
    elif state == "closed":
        qs = qs.exclude(status__in=OPEN)
    return qs, state


# ---------------------------------------------------------------- legal officer
@role_required("LEGAL_OFFICER")
def legal_queue(request):
    districts = district_ids_for(request.user, "LEGAL_OFFICER")
    qs = LegalVerificationRequest.objects.filter(
        Q(assigned_officer=request.user) | Q(assigned_officer__isnull=True, district_id__in=districts)
    ).select_related("agreement", "agreement__property", "version")
    qs, state = _filter(qs, request)
    return render(request, "review/legal_queue.html", {"requests": qs[:200], "state": state})


def _claimable_legal(request, pk):
    req = get_object_or_404(LegalVerificationRequest.objects.select_related("agreement", "version"), pk=pk)
    if req.assigned_officer_id == request.user.pk:
        return req
    if req.assigned_officer_id is None and req.district_id in district_ids_for(request.user, "LEGAL_OFFICER"):
        return req
    raise Http404


@role_required("LEGAL_OFFICER")
def legal_detail(request, pk):
    req = _claimable_legal(request, pk)
    form = LegalDecisionForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        if req.assigned_officer_id is None:
            LegalVerificationRequest.objects.filter(pk=req.pk, assigned_officer__isnull=True).update(
                assigned_officer=request.user)
            req.refresh_from_db()
        d = form.cleaned_data
        try:
            legal_services.decide_legal(request.user, req, d["decision"], reason=d["reason"],
                                        legal_reference=d["legal_reference"], notary_attested=d["notary_attested"],
                                        request=request)
            messages.success(request, _("Decision recorded."))
            return redirect("review:legal_detail", pk=pk)
        except DomainError as exc:
            messages.error(request, exc.message)
    return render(request, "review/application.html", _application_ctx(req.agreement, req.version, req, form, "legal"))


def _application_ctx(agreement, version, req, form, kind):
    parties = agreement.parties.select_related("user", "user__identity").exclude(status__in=["REMOVED", "REJECTED"])
    identity_docs = []
    for p in parties:
        ident = getattr(p.user, "identity", None) if p.user_id else None
        if ident:
            identity_docs += list(ident.documents.filter(is_current=True, scan_status="CLEAN"))
    return {"req": req, "agreement": agreement, "version": version, "form": form, "kind": kind,
            "content": version.content, "clauses": render_clauses(agreement.template, version.content),
            "content_hash": version.content_hash, "parties": parties,
            "consents": version.consents.filter(is_valid=True).select_related("user"),
            "documents": agreement.documents.filter(is_current=True, scan_status="CLEAN"),
            "property_docs": agreement.property.documents.filter(is_current=True, scan_status="CLEAN"),
            "identity_docs": identity_docs, "decisions": req.decisions.select_related("decided_by"),
            "witnesses": agreement.witnesses.all()}


@role_required("LEGAL_OFFICER")
def identity_queue(request):
    qs = IdentityVerificationRequest.objects.filter(
        Q(assigned_reviewer=request.user) | Q(assigned_reviewer__isnull=True)).exclude(
        identity__user=request.user).select_related("identity", "identity__user")
    qs, state = _filter(qs, request)
    return render(request, "review/identity_queue.html", {"requests": qs[:200], "state": state})


@role_required("LEGAL_OFFICER")
def identity_detail(request, pk):
    req = get_object_or_404(IdentityVerificationRequest.objects.select_related("identity", "identity__user"), pk=pk)
    if req.assigned_reviewer_id not in (None, request.user.pk) or req.identity.user_id == request.user.pk:
        raise Http404
    form = DecisionForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            decide_identity(request.user, req, form.cleaned_data["decision"], form.cleaned_data["reason"], request=request)
            messages.success(request, _("Decision recorded."))
            return redirect("review:identity_detail", pk=pk)
        except DomainError as exc:
            messages.error(request, exc.message)
    from apps.audit import services as audit

    audit.record("identity.documents_viewed", actor=request.user, target=req, request=request)
    return render(request, "review/identity_detail.html", {
        "req": req, "form": form, "identity": req.identity,
        "docs": req.identity.documents.filter(is_current=True), "decisions": req.decisions.select_related("decided_by")})


@role_required("LEGAL_OFFICER")
def property_queue(request):
    qs = PropertyVerificationRequest.objects.filter(
        Q(assigned_reviewer=request.user) | Q(assigned_reviewer__isnull=True)).exclude(
        property__landlord=request.user).select_related("property", "property__district")
    qs, state = _filter(qs, request)
    return render(request, "review/property_queue.html", {"requests": qs[:200], "state": state})


@role_required("LEGAL_OFFICER")
def property_detail(request, pk):
    req = get_object_or_404(PropertyVerificationRequest.objects.select_related("property", "property__landlord"), pk=pk)
    if req.assigned_reviewer_id not in (None, request.user.pk) or req.property.landlord_id == request.user.pk:
        raise Http404
    form = DecisionForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            decide_property(request.user, req, form.cleaned_data["decision"], form.cleaned_data["reason"], request=request)
            messages.success(request, _("Decision recorded."))
            return redirect("review:property_detail", pk=pk)
        except DomainError as exc:
            messages.error(request, exc.message)
    return render(request, "review/property_detail.html", {
        "req": req, "form": form, "property": req.property, "docs": req.property.documents.filter(is_current=True),
        "decisions": req.decisions.select_related("decided_by")})


@role_required("LEGAL_OFFICER")
def termination_queue(request):
    districts = district_ids_for(request.user, "LEGAL_OFFICER")
    qs = TerminationRequest.objects.filter(status="DISPUTED").filter(
        Q(agreement__property__district_id__in=districts) | Q(agreement__legal_requests__assigned_officer=request.user)
    ).exclude(agreement__parties__user=request.user).distinct().select_related("agreement")
    if request.method == "POST":
        tr = get_object_or_404(qs, pk=request.POST.get("termination"))
        try:
            legal_services.decide_disputed_termination(request.user, tr, request.POST.get("uphold") == "1",
                                                       request.POST.get("note", ""), request=request)
            messages.success(request, _("Legal decision recorded."))
        except DomainError as exc:
            messages.error(request, exc.message)
        return redirect("review:termination_queue")
    return render(request, "review/termination_queue.html", {"terminations": qs})


# ---------------------------------------------------------------- police officer
@role_required("POLICE_OFFICER")
def registration_queue(request):
    qs = PoliceRegistrationRequest.objects.filter(police_station_id__in=station_ids_for(request.user)).select_related(
        "agreement", "agreement__property", "police_station", "version")
    qs, state = _filter(qs, request)
    return render(request, "review/registration_queue.html", {"requests": qs[:200], "state": state})


@role_required("POLICE_OFFICER")
def registration_detail(request, pk):
    req = get_object_or_404(PoliceRegistrationRequest.objects.select_related("agreement", "version", "police_station"),
                            pk=pk)
    if req.police_station_id not in station_ids_for(request.user):
        from apps.audit import services as audit

        audit.record("registration.access", actor=request.user, target=req.agreement, outcome="DENIED", request=request)
        raise Http404
    form = PoliceDecisionForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            decide_registration(request.user, req, d["decision"], reason=d["reason"],
                                official_reference=d["official_reference"], request=request)
            messages.success(request, _("Decision recorded."))
            return redirect("review:registration_detail", pk=pk)
        except DomainError as exc:
            messages.error(request, exc.message)
    ctx = _application_ctx(req.agreement, req.version, req, form, "police")
    ctx["ack"] = req.agreement.generated_documents.filter(doc_type="REGISTRATION_ACK", version=req.version).first()
    return render(request, "review/application.html", ctx)
