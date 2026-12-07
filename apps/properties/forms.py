from django import forms
from django.utils.translation import gettext_lazy as _

from apps.jurisdictions.models import District, Province, Tehsil

from .models import Property, PropertyUnit

FC, FS = {"class": "form-control"}, {"class": "form-select"}


class PropertyForm(forms.ModelForm):
    unit_labels = forms.CharField(label=_("Rental units (one per line)"), required=False,
                                  widget=forms.Textarea(attrs={**FC, "rows": 3, "placeholder": "Ground floor\nFirst floor"}),
                                  help_text=_("Leave empty for a single unit covering the entire property."))

    class Meta:
        model = Property
        fields = ["title", "category", "ownership_type", "province", "district", "tehsil", "city", "area",
                  "house_number", "street_number", "complete_address", "postal_code", "ownership_document_reference"]
        widgets = {f: forms.TextInput(attrs=FC) for f in ["title", "city", "area", "house_number", "street_number",
                                                          "complete_address", "postal_code",
                                                          "ownership_document_reference"]}
        widgets.update({f: forms.Select(attrs=FS) for f in ["category", "ownership_type", "province", "district",
                                                            "tehsil"]})

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["province"].queryset = Province.objects.filter(is_active=True)
        self.fields["district"].queryset = District.objects.filter(is_active=True)
        self.fields["tehsil"].queryset = Tehsil.objects.filter(is_active=True).select_related("district")
        if self.instance.pk:
            del self.fields["unit_labels"]

    def clean(self):
        data = super().clean()
        p, d, t = data.get("province"), data.get("district"), data.get("tehsil")
        if p and d and d.province_id != p.pk:
            self.add_error("district", _("District is not in the selected province."))
        if d and t and t.district_id != d.pk:
            self.add_error("tehsil", _("Tehsil is not in the selected district."))
        return data


class UnitForm(forms.ModelForm):
    class Meta:
        model = PropertyUnit
        fields = ["label", "floor", "description", "bedrooms", "allows_shared_tenancy"]
        widgets = {"label": forms.TextInput(attrs=FC), "floor": forms.TextInput(attrs=FC),
                   "description": forms.TextInput(attrs=FC), "bedrooms": forms.NumberInput(attrs=FC),
                   "allows_shared_tenancy": forms.CheckboxInput(attrs={"class": "form-check-input"})}
