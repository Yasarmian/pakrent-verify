import json

from django import forms
from django.utils.translation import gettext_lazy as _

from apps.accounts.models import User
from apps.accounts.roles import RoleCode
from apps.jurisdictions.models import District, JurisdictionPolicy, PoliceStation, Tehsil


def _style(form):
    for f in form.fields.values():
        w = f.widget
        if isinstance(w, forms.CheckboxInput):
            w.attrs.setdefault("class", "form-check-input")
        elif isinstance(w, forms.Select):
            w.attrs.setdefault("class", "form-select")
        else:
            w.attrs.setdefault("class", "form-control")


class BootstrapForm(forms.Form):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self)


class BootstrapModelForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self)


class StationForm(BootstrapModelForm):
    class Meta:
        model = PoliceStation
        fields = ["district", "tehsil", "code", "name", "office_address", "is_active"]

    def __init__(self, *args, districts=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["district"].queryset = District.objects.filter(pk__in=districts or [])
        self.fields["tehsil"].queryset = Tehsil.objects.filter(district_id__in=districts or [])

    def clean(self):
        data = super().clean()
        if data.get("tehsil") and data.get("district") and data["tehsil"].district_id != data["district"].pk:
            raise forms.ValidationError(_("The tehsil does not belong to the selected district."))
        return data


class AreaMappingForm(BootstrapForm):
    tehsil = forms.ModelChoiceField(queryset=Tehsil.objects.none(), label=_("Tehsil"))
    area_name = forms.CharField(max_length=120, label=_("Area / locality"))
    postal_code = forms.CharField(max_length=10, required=False, label=_("Postal code"))
    police_station = forms.ModelChoiceField(queryset=PoliceStation.objects.none(), label=_("Police station"))

    def __init__(self, *args, districts=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["tehsil"].queryset = Tehsil.objects.filter(district_id__in=districts or [])
        self.fields["police_station"].queryset = PoliceStation.objects.filter(district_id__in=districts or [],
                                                                              is_active=True)


class AssignmentForm(BootstrapForm):
    email = forms.EmailField(label=_("Officer e-mail (existing account)"))
    kind = forms.ChoiceField(choices=[("POLICE_OFFICER", _("Police officer at station")),
                                      ("LEGAL_OFFICER", _("Legal reviewer for district"))], label=_("Assignment"))
    police_station = forms.ModelChoiceField(queryset=PoliceStation.objects.none(), required=False,
                                            label=_("Police station"))
    district = forms.ModelChoiceField(queryset=District.objects.none(), required=False, label=_("District"))
    valid_until = forms.DateField(required=False, widget=forms.DateInput(attrs={"type": "date"}),
                                  label=_("Valid until (optional)"))

    def __init__(self, *args, districts=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["district"].queryset = District.objects.filter(pk__in=districts or [])
        self.fields["police_station"].queryset = PoliceStation.objects.filter(district_id__in=districts or [],
                                                                              is_active=True)

    def clean(self):
        data = super().clean()
        user = User.objects.filter(email__iexact=data.get("email", "")).first()
        if not user:
            raise forms.ValidationError(_("No account with this e-mail."))
        role = data.get("kind")
        if role and not user.has_role(role):
            raise forms.ValidationError(_("This account does not hold an approved %(role)s role.") % {"role": role})
        if role == "POLICE_OFFICER" and not data.get("police_station"):
            raise forms.ValidationError(_("Choose a police station."))
        if role == "LEGAL_OFFICER" and not data.get("district"):
            raise forms.ValidationError(_("Choose a district."))
        data["user"] = user
        return data


class DistrictAdminForm(BootstrapForm):
    email = forms.EmailField(label=_("User e-mail (existing account)"))
    district = forms.ModelChoiceField(queryset=District.objects.none(), label=_("District"))

    def __init__(self, *args, districts=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["district"].queryset = District.objects.filter(pk__in=districts or [])

    def clean_email(self):
        user = User.objects.filter(email__iexact=self.cleaned_data["email"]).first()
        if not user:
            raise forms.ValidationError(_("No account with this e-mail."))
        self.cleaned_data["user"] = user
        return self.cleaned_data["email"]


class PolicyForm(BootstrapModelForm):
    required_documents_text = forms.CharField(
        required=False, label=_("Required documents (category codes, comma separated)"),
        help_text=_("e.g. OWNERSHIP_PROOF, TENANT_PHOTO"))

    class Meta:
        model = JurisdictionPolicy
        fields = ["name", "effective_from", "legal_review_required", "notary_attestation_required",
                  "police_registration_required", "registration_deadline_days", "references_required",
                  "occupant_details_required", "occupant_details_note", "legal_basis"]
        widgets = {"effective_from": forms.DateInput(attrs={"type": "date"}), "legal_basis": forms.Textarea(
            attrs={"rows": 4})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk:
            self.fields["required_documents_text"].initial = ", ".join(self.instance.required_documents or [])


class GrantRoleForm(BootstrapForm):
    role = forms.ChoiceField(choices=[(c.value, c.label) for c in RoleCode if c != RoleCode.SYSTEM_ADMIN],
                             label=_("Role"))
    note = forms.CharField(max_length=255, required=False, label=_("Note"))


class SuspendForm(BootstrapForm):
    reason = forms.CharField(max_length=255, required=False, label=_("Reason"))


class TemplateVersionForm(BootstrapForm):
    name = forms.CharField(max_length=120, label=_("Name"))
    clauses = forms.CharField(widget=forms.Textarea(attrs={"rows": 18, "class": "form-control font-monospace"}),
                              label=_("Clauses (JSON list of {\"title\", \"text\"})"))

    def clean_clauses(self):
        try:
            value = json.loads(self.cleaned_data["clauses"])
        except json.JSONDecodeError as exc:
            raise forms.ValidationError(_("Invalid JSON: %(e)s") % {"e": exc})
        if not isinstance(value, list) or not value or not all(
                isinstance(c, dict) and set(c) == {"title", "text"} and all(isinstance(v, str) for v in c.values())
                for c in value):
            raise forms.ValidationError(_("Expected a non-empty list of objects with exactly 'title' and 'text'."))
        from django.template import Template, TemplateSyntaxError

        for c in value:
            if "{%" in c["text"]:
                raise forms.ValidationError(_("Template tags are not allowed in clauses; use {{ variables }} only."))
            try:
                Template(c["text"])
            except TemplateSyntaxError as exc:
                raise forms.ValidationError(str(exc))
        return value


class SettingForm(BootstrapForm):
    key = forms.SlugField(max_length=80, label=_("Key"))
    value = forms.CharField(widget=forms.Textarea(attrs={"rows": 3}), label=_("Value (JSON)"))
    description = forms.CharField(max_length=255, required=False, label=_("Description"))

    def clean_value(self):
        try:
            return json.loads(self.cleaned_data["value"])
        except json.JSONDecodeError as exc:
            raise forms.ValidationError(_("Invalid JSON: %(e)s") % {"e": exc})
