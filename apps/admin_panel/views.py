"""Administrative screens for district, provincial and system administrators.

Scope rules:
* district admins see and manage only their own districts;
* provincial admins manage every district of their province(s), policies and district admins;
* system admins manage users, roles, templates, settings and security, and see everything.
Every change is audited."""
import json

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from apps.accounts import services as account_services
from apps.accounts.models import User, UserRole
from apps.agreements.models import AgreementStatus, AgreementTemplate, RentalAgreement
from apps.audit import services as audit
from apps.audit.models import AuditCheckpoint, AuditLog, SecurityEvent
from apps.core.decorators import role_required
from apps.core.exceptions import DomainError
from apps.core.models import SystemSetting
from apps.jurisdictions.models import District, Jurisdiction, JurisdictionPolicy, OfficerAssignment, PoliceStation
from apps.jurisdictions.services import admin_district_ids, province_ids_for

from . import forms

ADMINS = ("DISTRICT_ADMIN", "PROVINCIAL_ADMIN", "SYSTEM_ADMIN")


def _districts(user):
    if user.has_role("SYSTEM_ADMIN"):
        return set(District.objects.values_list("id", flat=True))
    return admin_district_ids(user)


def _paginate(request, qs, n=25):
    return Paginator(qs, n).get_page(request.GET.get("page"))


@role_required(*ADMINS)
def applications(request):
    qs = RentalAgreement.objects.filter(property__district_id__in=_districts(request.user)).select_related(
        "property", "property__district", "landlord", "police_station").order_by("-updated_at")
    status = request.GET.get("status", "")
    if status:
        qs = qs.filter(status=status)
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(reference__icontains=q)
    return render(request, "admin_panel/applications.html", {
        "page": _paginate(request, qs), "statuses": AgreementStatus.choices, "status": status, "q": q})


@role_required(*ADMINS)
def stations(request):
    districts = _districts(request.user)
    station_form = forms.StationForm(prefix="st", districts=districts)
    area_form = forms.AreaMappingForm(prefix="ar", districts=districts)
    if request.method == "POST":
        if "st-code" in request.POST:
            instance = None
            if request.POST.get("station_id"):
                instance = get_object_or_404(PoliceStation, pk=request.POST["station_id"], district_id__in=districts)
            station_form = forms.StationForm(request.POST, prefix="st", districts=districts, instance=instance)
            if station_form.is_valid():
                st = station_form.save()
                audit.record("station.save", actor=request.user, target=st, request=request,
                             metadata={"code": st.code, "active": st.is_active})
                messages.success(request, _("Police station saved."))
                return redirect("admin_panel:stations")
        else:
            area_form = forms.AreaMappingForm(request.POST, prefix="ar", districts=districts)
            if area_form.is_valid():
                d = area_form.cleaned_data
                if d["police_station"].district_id != d["tehsil"].district_id:
                    area_form.add_error(None, _("The police station must be in the tehsil's district."))
                else:
                    j, _created = Jurisdiction.objects.update_or_create(
                        tehsil=d["tehsil"], area_name=d["area_name"].strip(), postal_code=d["postal_code"].strip(),
                        defaults={"police_station": d["police_station"], "is_active": True})
                    audit.record("jurisdiction.map", actor=request.user, target=j, request=request,
                                 metadata={"area": j.area_name, "station": d["police_station"].code})
                    messages.success(request, _("Locality mapping saved."))
                    return redirect("admin_panel:stations")
    return render(request, "admin_panel/stations.html", {
        "stations": PoliceStation.objects.filter(district_id__in=districts).select_related("district", "tehsil"),
        "areas": Jurisdiction.objects.filter(tehsil__district_id__in=districts).select_related(
            "tehsil", "police_station").order_by("tehsil__name", "area_name"),
        "station_form": station_form, "area_form": area_form})


@role_required(*ADMINS)
def assignments(request):
    districts = _districts(request.user)
    form = forms.AssignmentForm(request.POST or None, districts=districts)
    if request.method == "POST" and "deactivate" in request.POST:
        a = get_object_or_404(OfficerAssignment, pk=request.POST["deactivate"], kind__in=["POLICE_OFFICER",
                                                                                          "LEGAL_OFFICER"])
        if not (a.district_id in districts or (a.police_station and a.police_station.district_id in districts)):
            raise PermissionDenied
        a.is_active = False
        a.valid_until = timezone.localdate()
        a.save(update_fields=["is_active", "valid_until", "updated_at"])
        audit.record("assignment.deactivate", actor=request.user, target=a, request=request)
        messages.success(request, _("Assignment ended."))
        return redirect("admin_panel:assignments")
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        if d["user"].pk == request.user.pk:
            form.add_error(None, _("You cannot assign yourself."))
        else:
            try:
                a = OfficerAssignment.objects.create(
                    user=d["user"], kind=d["kind"], assigned_by=request.user, valid_until=d.get("valid_until"),
                    police_station=d["police_station"] if d["kind"] == "POLICE_OFFICER" else None,
                    district=d["district"] if d["kind"] == "LEGAL_OFFICER" else None)
            except IntegrityError:
                form.add_error(None, _("This assignment already exists."))
            else:
                audit.record("assignment.create", actor=request.user, target=a, request=request,
                             metadata={"kind": a.kind})
                messages.success(request, _("Assignment created."))
                return redirect("admin_panel:assignments")
    qs = OfficerAssignment.objects.filter(Q(district_id__in=districts) | Q(police_station__district_id__in=districts),
                                          kind__in=["POLICE_OFFICER", "LEGAL_OFFICER"]).select_related(
        "user", "police_station", "district").order_by("-is_active", "kind")
    return render(request, "admin_panel/assignments.html", {"assignments": qs, "form": form})


@role_required("PROVINCIAL_ADMIN", "SYSTEM_ADMIN")
def policies(request):
    if request.user.has_role("SYSTEM_ADMIN"):
        qs = JurisdictionPolicy.objects.all()
    else:
        qs = JurisdictionPolicy.objects.filter(province_id__in=province_ids_for(request.user))
    qs = qs.select_related("province", "district").order_by("province__name", "district__name", "-version")
    edit = None
    if request.GET.get("edit"):
        edit = get_object_or_404(qs, pk=request.GET["edit"])
    form = forms.PolicyForm(request.POST or None, instance=edit) if edit else None
    if request.method == "POST" and form and form.is_valid():
        # Policies are versioned: never edit in place, so past applications stay traceable to the rules they met.
        with transaction.atomic():
            old = JurisdictionPolicy.objects.select_for_update().get(pk=edit.pk)
            new = form.save(commit=False)
            new.pk = None
            new.id = None
            new._state.adding = True
            new.province, new.district = old.province, old.district
            new.version = old.version + 1
            new.required_documents = [c.strip().upper() for c in form.cleaned_data["required_documents_text"].split(",")
                                      if c.strip()]
            new.updated_by = request.user
            new.is_active = True
            JurisdictionPolicy.objects.filter(pk=old.pk).update(is_active=False)
            new.save()
        audit.record("policy.new_version", actor=request.user, target=new, request=request,
                     metadata={"version": new.version, "from": old.pk})
        messages.success(request, _("Policy version %(v)s is now active.") % {"v": new.version})
        return redirect("admin_panel:policies")
    return render(request, "admin_panel/policies.html", {"policies": qs, "form": form, "edit": edit})


@role_required("PROVINCIAL_ADMIN", "SYSTEM_ADMIN")
def district_admins(request):
    districts = _districts(request.user)
    form = forms.DistrictAdminForm(request.POST or None, districts=districts)
    if request.method == "POST" and form.is_valid():
        user, district = form.cleaned_data["user"], form.cleaned_data["district"]
        try:
            with transaction.atomic():
                account_services.grant_role(request.user, user, "DISTRICT_ADMIN", note=f"District {district.code}",
                                            request=request)
                OfficerAssignment.objects.get_or_create(user=user, kind="DISTRICT_ADMIN", district=district,
                                                        is_active=True, defaults={"assigned_by": request.user})
        except DomainError as exc:
            form.add_error(None, exc.message)
        else:
            audit.record("district_admin.assign", actor=request.user, target=user, request=request,
                         metadata={"district": district.code})
            messages.success(request, _("District administrator assigned."))
            return redirect("admin_panel:district_admins")
    qs = OfficerAssignment.objects.filter(kind="DISTRICT_ADMIN", district_id__in=districts).select_related(
        "user", "district")
    return render(request, "admin_panel/district_admins.html", {"assignments": qs, "form": form})


@role_required("SYSTEM_ADMIN")
def users(request):
    qs = User.objects.prefetch_related("user_roles__role").order_by("-date_joined")
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(Q(email__icontains=q) | Q(full_name__icontains=q))
    return render(request, "admin_panel/users.html", {"page": _paginate(request, qs), "q": q})


@role_required("SYSTEM_ADMIN")
def user_detail(request, pk):
    target = get_object_or_404(User, pk=pk)
    grant_form, suspend_form = forms.GrantRoleForm(prefix="g"), forms.SuspendForm(prefix="s")
    if request.method == "POST":
        try:
            action = request.POST.get("action")
            if action == "grant":
                grant_form = forms.GrantRoleForm(request.POST, prefix="g")
                if grant_form.is_valid():
                    account_services.grant_role(request.user, target, grant_form.cleaned_data["role"],
                                                note=grant_form.cleaned_data["note"], request=request)
                    messages.success(request, _("Role granted."))
                    return redirect("admin_panel:user_detail", pk=pk)
            elif action == "revoke":
                ur = get_object_or_404(UserRole, pk=request.POST.get("user_role"), user=target)
                account_services.revoke_role(request.user, ur, request=request)
                messages.success(request, _("Role revoked."))
                return redirect("admin_panel:user_detail", pk=pk)
            elif action in ("suspend", "unsuspend"):
                suspend_form = forms.SuspendForm(request.POST, prefix="s")
                if suspend_form.is_valid():
                    account_services.set_suspension(request.user, target, action == "suspend",
                                                    reason=suspend_form.cleaned_data["reason"], request=request)
                    messages.success(request, _("Account updated."))
                    return redirect("admin_panel:user_detail", pk=pk)
            elif action == "revoke_sessions":
                account_services.revoke_all_sessions(target)
                audit.record("sessions.revoke_all", actor=request.user, target=target, request=request)
                messages.success(request, _("All sessions revoked."))
                return redirect("admin_panel:user_detail", pk=pk)
        except DomainError as exc:
            messages.error(request, exc.message)
    return render(request, "admin_panel/user_detail.html", {
        "target": target, "roles": target.user_roles.select_related("role", "decided_by"),
        "assignments": target.assignments.select_related("police_station", "district", "province"),
        "grant_form": grant_form, "suspend_form": suspend_form,
        "events": AuditLog.objects.filter(Q(actor=target) | Q(target_id=str(target.pk)))[:15]})


@role_required("SYSTEM_ADMIN")
def role_requests(request):
    if request.method == "POST":
        ur = get_object_or_404(UserRole, pk=request.POST.get("user_role"), status="PENDING")
        try:
            account_services.decide_role_request(request.user, ur, request.POST.get("decision") == "approve",
                                                 note=request.POST.get("note", "")[:255], request=request)
            messages.success(request, _("Decision recorded."))
        except DomainError as exc:
            messages.error(request, exc.message)
        return redirect("admin_panel:role_requests")
    qs = UserRole.objects.filter(status="PENDING").select_related("user", "role").prefetch_related(
        "user__professional_profiles").order_by("requested_at")
    return render(request, "admin_panel/role_requests.html", {"requests": qs})


@role_required("SYSTEM_ADMIN")
def templates(request):
    qs = AgreementTemplate.objects.select_related("province").order_by("code", "language", "-version")
    base = None
    form = None
    if request.GET.get("from"):
        base = get_object_or_404(AgreementTemplate, pk=request.GET["from"])
        form = forms.TemplateVersionForm(request.POST or None, initial={
            "name": base.name, "clauses": json.dumps(base.clauses, ensure_ascii=False, indent=2)})
        if request.method == "POST" and form.is_valid():
            with transaction.atomic():
                latest = AgreementTemplate.objects.select_for_update().filter(
                    code=base.code, language=base.language).order_by("-version").first()
                new = AgreementTemplate.objects.create(
                    code=base.code, language=base.language, version=latest.version + 1, province=base.province,
                    purpose=base.purpose, name=form.cleaned_data["name"], clauses=form.cleaned_data["clauses"])
                AgreementTemplate.objects.filter(code=base.code, language=base.language).exclude(pk=new.pk).update(
                    is_active=False)
            audit.record("template.new_version", actor=request.user, target=new, request=request,
                         metadata={"code": new.code, "version": new.version, "language": new.language})
            messages.success(request, _("Template version %(v)s created. Existing agreements keep their version.")
                             % {"v": new.version})
            return redirect("admin_panel:templates")
    return render(request, "admin_panel/templates.html", {"templates": qs, "form": form, "base": base})


@role_required("SYSTEM_ADMIN")
def system_settings(request):
    form = forms.SettingForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        s, _created = SystemSetting.objects.update_or_create(
            key=d["key"], defaults={"value": d["value"], "description": d["description"], "updated_by": request.user})
        audit.record("setting.update", actor=request.user, target_type="SystemSetting", target_id=s.key,
                     request=request)
        messages.success(request, _("Setting saved."))
        return redirect("admin_panel:settings")
    from django.conf import settings as dj

    runtime = {k: getattr(dj, k, "") for k in ("DEMO_MODE", "IDENTITY_VERIFICATION_PROVIDER",
                                              "POLICE_VERIFICATION_PROVIDER", "SMS_PROVIDER", "EMAIL_BACKEND")}
    return render(request, "admin_panel/settings.html", {"settings_list": SystemSetting.objects.order_by("key"),
                                                         "form": form, "runtime": runtime})


@role_required("SYSTEM_ADMIN")
def security(request):
    if request.method == "POST":
        ev = get_object_or_404(SecurityEvent, pk=request.POST.get("event"))
        SecurityEvent.objects.filter(pk=ev.pk).update(resolved=True)
        audit.record("security_event.resolve", actor=request.user, target_type="SecurityEvent", target_id=str(ev.pk),
                     request=request)
        return redirect("admin_panel:security")
    qs = SecurityEvent.objects.select_related("user").order_by("-created_at")
    kind = request.GET.get("kind", "")
    if kind:
        qs = qs.filter(kind=kind)
    return render(request, "admin_panel/security.html", {"page": _paginate(request, qs, 40),
                                                         "kinds": SecurityEvent.Kind.choices, "kind": kind})


@role_required("SYSTEM_ADMIN", "DISTRICT_ADMIN", "PROVINCIAL_ADMIN")
def audit_trail(request):
    qs = AuditLog.objects.order_by("-id")
    if not request.user.has_role("SYSTEM_ADMIN"):
        # Oversight admins only see events about agreements in their districts.
        refs = RentalAgreement.objects.filter(property__district_id__in=_districts(request.user)).values_list(
            "reference", flat=True)
        qs = qs.filter(target_ref__in=list(refs))
    action = request.GET.get("action", "").strip()
    if action:
        qs = qs.filter(action__startswith=action)
    ref = request.GET.get("ref", "").strip()
    if ref:
        qs = qs.filter(target_ref__icontains=ref)
    chain = None
    if request.method == "POST" and request.user.has_role("SYSTEM_ADMIN"):
        ok, count, bad = audit.verify_chain()
        chain = {"ok": ok, "count": count, "bad": bad}
        audit.record("audit.verify_chain", actor=request.user, request=request, metadata=chain)
    return render(request, "admin_panel/audit.html", {
        "page": _paginate(request, qs, 50), "action": action, "ref": ref, "chain": chain,
        "checkpoint": AuditCheckpoint.objects.order_by("-id").first()})
