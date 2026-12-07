from django import forms
from django.utils.translation import gettext_lazy as _

from apps.accounts.models import User
from apps.properties.models import Property, PropertyUnit

from .models import AgreementTerms, Witness

FC, FS = {"class": "form-control"}, {"class": "form-select"}
DATE = {"class": "form-control", "type": "date"}
CHECK = {"class": "form-check-input"}


class TermsForm(forms.ModelForm):
    class Meta:
        model = AgreementTerms
        exclude = ["version", "created_at", "updated_at"]
        help_texts = {"end_date": _("Leases for a term exceeding one year may require registration with the "
                                    "Sub-Registrar (Registration Act 1908, s.17). Seek legal advice for longer "
                                    "terms.")}
        widgets = {
            "purpose": forms.Select(attrs=FS), "currency": forms.TextInput(attrs={**FC, "readonly": True}),
            "monthly_rent": forms.NumberInput(attrs={**FC, "step": "0.01", "min": "1"}),
            "security_deposit": forms.NumberInput(attrs={**FC, "step": "0.01", "min": "0"}),
            "advance_rent": forms.NumberInput(attrs={**FC, "step": "0.01", "min": "0"}),
            "start_date": forms.DateInput(attrs=DATE, format="%Y-%m-%d"),
            "end_date": forms.DateInput(attrs=DATE, format="%Y-%m-%d"),
            "possession_date": forms.DateInput(attrs=DATE, format="%Y-%m-%d"),
            "payment_due_day": forms.NumberInput(attrs={**FC, "min": 1, "max": 28}),
            "rent_increase_percent": forms.NumberInput(attrs={**FC, "step": "0.01", "min": 0, "max": 100}),
            "rent_increase_interval_months": forms.NumberInput(attrs={**FC, "min": 1}),
            "notice_period_days": forms.NumberInput(attrs={**FC, "min": 0}),
            "subletting_allowed": forms.CheckboxInput(attrs=CHECK),
            **{f: forms.Textarea(attrs={**FC, "rows": 2}) for f in [
                "utilities_responsibility", "maintenance_responsibility", "usage_restrictions", "subletting_conditions",
                "damage_responsibility", "termination_conditions", "additional_conditions"]},
        }

    def clean_currency(self):
        return "PKR"

    def clean(self):
        data = super().clean()
        s, e = data.get("start_date"), data.get("end_date")
        if s and e and e <= s:
            self.add_error("end_date", _("The end date must be after the start date."))
        p = data.get("possession_date")
        if p and e and p > e:
            self.add_error("possession_date", _("Possession must be within the agreement period."))
        return data


class UnitChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return f"{obj.property.title} - {obj.label} ({obj.get_occupancy_display()})"


class AgreementStartForm(forms.Form):
    unit = UnitChoiceField(label=_("Property and rental unit"), queryset=PropertyUnit.objects.none(),
                           widget=forms.Select(attrs=FS))
    language = forms.ChoiceField(label=_("Agreement language"), choices=[("en", "English"), ("ur", "اردو (Urdu)")],
                                 widget=forms.Select(attrs=FS))

    def __init__(self, *args, user=None, landlord=None, **kwargs):
        super().__init__(*args, **kwargs)
        owner = landlord or user
        self.fields["unit"].queryset = (PropertyUnit.objects.filter(property__landlord=owner, is_active=True,
                                                                    property__is_active=True)
                                        .select_related("property"))


class DealerLandlordForm(forms.Form):
    landlord_email = forms.EmailField(label=_("Landlord's registered email"), widget=forms.EmailInput(attrs=FC))
    property_reference = forms.CharField(label=_("Property reference (PRV-PR-...)"), widget=forms.TextInput(attrs=FC))

    def clean(self):
        data = super().clean()
        landlord = User.objects.filter(email=(data.get("landlord_email") or "").lower(),
                                       user_roles__role__code="LANDLORD", user_roles__status="APPROVED").first()
        prop = Property.objects.filter(reference=(data.get("property_reference") or "").strip().upper(),
                                       landlord=landlord).first() if landlord else None
        if prop is None:
            raise forms.ValidationError(_("No property with this reference is registered to that landlord."))
        data["landlord"], data["property"] = landlord, prop
        return data


class InviteForm(forms.Form):
    full_name = forms.CharField(label=_("Tenant's full name"), widget=forms.TextInput(attrs=FC))
    email = forms.EmailField(label=_("Tenant's email"), widget=forms.EmailInput(attrs=FC))
    role = forms.ChoiceField(label=_("Role"), choices=[("TENANT", _("Tenant")), ("CO_TENANT", _("Joint tenant"))],
                             widget=forms.Select(attrs=FS))


class WitnessForm(forms.Form):
    kind = forms.ChoiceField(label=_("Type"), choices=Witness.Kind.choices, widget=forms.Select(attrs=FS))
    full_name = forms.CharField(label=_("Full name"), widget=forms.TextInput(attrs=FC))
    relationship = forms.CharField(label=_("Relationship"), required=False, widget=forms.TextInput(attrs=FC))
    identity_number = forms.CharField(label=_("CNIC (required for references)"), required=False,
                                      widget=forms.TextInput(attrs={**FC, "autocomplete": "off"}))
    mobile = forms.CharField(label=_("Mobile"), required=False, widget=forms.TextInput(attrs=FC))
    age = forms.IntegerField(label=_("Age (occupants)"), required=False, min_value=0, max_value=120,
                             widget=forms.NumberInput(attrs=FC))
    notice_acknowledged = forms.BooleanField(
        label=_("I confirm this person was told their details will be shared with reviewers and police for "
                "tenancy registration"), widget=forms.CheckboxInput(attrs=CHECK))


class ConsentForm(forms.Form):
    version_id = forms.UUIDField(widget=forms.HiddenInput)
    content_hash = forms.CharField(widget=forms.HiddenInput)
    accept = forms.BooleanField(label=_("I have read the agreement and accept the consent statement above"),
                                widget=forms.CheckboxInput(attrs=CHECK))
    typed_signature = forms.CharField(label=_("Type your full name (optional, for presentation only)"),
                                      required=False, widget=forms.TextInput(attrs=FC))
    code = forms.RegexField(label=_("One-time code"), regex=r"^\d{6}$",
                            widget=forms.TextInput(attrs={"class": "form-control otp-input", "inputmode": "numeric",
                                                          "autocomplete": "one-time-code"}))


class RenewalForm(forms.Form):
    proposed_end_date = forms.DateField(label=_("Proposed new end date"), widget=forms.DateInput(attrs=DATE))
    proposed_monthly_rent = forms.DecimalField(label=_("Proposed monthly rent (PKR)"), min_value=1, max_digits=12,
                                               decimal_places=2, widget=forms.NumberInput(attrs=FC))
    notes = forms.CharField(label=_("Notes"), required=False, widget=forms.Textarea(attrs={**FC, "rows": 2}))


class TerminationForm(forms.Form):
    reason = forms.CharField(label=_("Reason"), widget=forms.Textarea(attrs={**FC, "rows": 3}))
    notice_date = forms.DateField(label=_("Notice date"), widget=forms.DateInput(attrs=DATE))
    intended_vacation_date = forms.DateField(label=_("Intended vacation date"), widget=forms.DateInput(attrs=DATE))


class PaymentForm(forms.Form):
    amount_received = forms.DecimalField(label=_("Amount received (PKR)"), min_value=0, max_digits=12,
                                         decimal_places=2, widget=forms.NumberInput(attrs=FC))
    payment_date = forms.DateField(label=_("Payment date"), widget=forms.DateInput(attrs=DATE))
    method = forms.ChoiceField(label=_("Method"), widget=forms.Select(attrs=FS), choices=[
        ("CASH", _("Cash")), ("BANK_TRANSFER", _("Bank transfer")), ("CHEQUE", _("Cheque")),
        ("JAZZCASH", _("JazzCash (recorded manually)")), ("EASYPAISA", _("Easypaisa (recorded manually)")),
        ("OTHER", _("Other"))])
    receipt_reference = forms.CharField(label=_("Receipt reference"), required=False, widget=forms.TextInput(attrs=FC))
