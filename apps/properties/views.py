from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _

from apps.accounts.forms import DocumentUploadForm
from apps.core.decorators import role_required
from apps.core.exceptions import DomainError
from apps.documents.models import DocumentCategory
from apps.documents.services import store_document

from . import services
from .forms import PropertyForm, UnitForm
from .models import Property


def _own_property(request, pk):
    prop = get_object_or_404(Property, pk=pk)
    if prop.landlord_id != request.user.pk:
        raise PermissionDenied
    return prop


@role_required("LANDLORD")
def property_list(request):
    props = (Property.objects.filter(landlord=request.user, is_active=True)
             .select_related("district", "police_station")
             .annotate(unit_count=Count("units", distinct=True),
                       occupied=Count("units", filter=Q(units__occupancy="OCCUPIED"), distinct=True)))
    return render(request, "properties/list.html", {"properties": props})


@role_required("LANDLORD")
def property_create(request):
    form = PropertyForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        data = {k: v for k, v in form.cleaned_data.items() if k != "unit_labels"}
        labels = (form.cleaned_data.get("unit_labels") or "").splitlines()
        try:
            prop = services.create_property(request.user, unit_labels=labels, request=request, **data)
        except DomainError as exc:
            messages.error(request, exc.message)
        else:
            if prop.police_station_id is None:
                messages.warning(request, _("No police station could be matched automatically. The district "
                                            "administrator will correct the jurisdiction."))
            messages.success(request, _("Property registered."))
            return redirect("properties:detail", pk=prop.pk)
    return render(request, "properties/form.html", {"form": form, "title": _("Register a property")})


@role_required("LANDLORD")
def property_edit(request, pk):
    prop = _own_property(request, pk)
    form = PropertyForm(request.POST or None, instance=Property.objects.get(pk=prop.pk))
    if request.method == "POST" and form.is_valid():
        try:
            services.update_property(request.user, prop, request=request, **form.cleaned_data)
            messages.success(request, _("Property updated."))
            return redirect("properties:detail", pk=prop.pk)
        except DomainError as exc:
            messages.error(request, exc.message)
    return render(request, "properties/form.html", {"form": form, "title": _("Edit property"), "property": prop})


@role_required("LANDLORD")
def property_detail(request, pk):
    prop = _own_property(request, pk)
    unit_form, upload = UnitForm(), DocumentUploadForm()
    if request.method == "POST":
        action = request.POST.get("action")
        try:
            if action == "add_unit":
                unit_form = UnitForm(request.POST)
                if unit_form.is_valid():
                    services.add_unit(request.user, prop, request=request, **unit_form.cleaned_data)
                    messages.success(request, _("Unit added."))
                    return redirect("properties:detail", pk=pk)
            elif action == "upload":
                upload = DocumentUploadForm(request.POST, request.FILES)
                category = request.POST.get("category")
                if category not in (DocumentCategory.OWNERSHIP, DocumentCategory.PROPERTY_PHOTO,
                                    DocumentCategory.AUTHORIZATION_LETTER):
                    raise DomainError(_("Choose a document type."))
                if upload.is_valid():
                    doc = store_document(upload.cleaned_data["file"], category=category, uploaded_by=request.user,
                                         property=prop, request=request)
                    messages.success(request, _("Document uploaded.") if doc.scan_status == "CLEAN"
                                     else _("The file failed security checks and was quarantined."))
                    return redirect("properties:detail", pk=pk)
            elif action == "submit_verification":
                services.submit_property_verification(request.user, prop, request=request)
                messages.success(request, _("Ownership evidence submitted for manual review."))
                return redirect("properties:detail", pk=pk)
        except DomainError as exc:
            messages.error(request, exc.message)
    units = prop.units.annotate(agreement_count=Count("agreements"))
    agreements = prop.agreements.select_related("unit").order_by("-created_at")[:20]
    return render(request, "properties/detail.html", {
        "property": prop, "units": units, "unit_form": unit_form, "upload": upload, "agreements": agreements,
        "documents": prop.documents.filter(is_current=True), "requests": prop.verification_requests.all()[:5]})
