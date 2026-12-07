from django import forms
from django.contrib.auth import password_validation
from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _

from apps.core.validators import normalize_pk_mobile
from apps.jurisdictions.models import District

from .models import User, UserProfile
from .roles import RoleCode, SELF_REGISTRABLE

FC = {"class": "form-control"}
FS = {"class": "form-select"}


class RegistrationForm(forms.Form):
    full_name = forms.CharField(label=_("Full name"), max_length=150, widget=forms.TextInput(attrs={**FC, "autocomplete": "name"}))
    email = forms.EmailField(label=_("Email address"), widget=forms.EmailInput(attrs={**FC, "autocomplete": "email"}))
    mobile_number = forms.CharField(label=_("Mobile number"), help_text=_("Pakistani mobile, e.g. 0300-1234567"),
                                    widget=forms.TextInput(attrs={**FC, "autocomplete": "tel", "inputmode": "tel"}))
    account_type = forms.ChoiceField(label=_("Account type"),
                                     choices=[(c.value, c.label) for c in RoleCode if c in SELF_REGISTRABLE],
                                     widget=forms.Select(attrs=FS),
                                     help_text=_("Professional accounts (dealer, legal, police) require approval."))
    organization = forms.CharField(label=_("Organisation / office (professionals)"), required=False,
                                   widget=forms.TextInput(attrs=FC))
    license_or_service_number = forms.CharField(label=_("Licence, enrolment or service number (professionals)"),
                                                required=False, widget=forms.TextInput(attrs=FC))
    district = forms.ModelChoiceField(label=_("District (professionals)"), required=False,
                                      queryset=District.objects.filter(is_active=True), widget=forms.Select(attrs=FS))
    password1 = forms.CharField(label=_("Password"), widget=forms.PasswordInput(attrs={**FC, "autocomplete": "new-password"}),
                                help_text=_("At least 10 characters; avoid common passwords."))
    password2 = forms.CharField(label=_("Confirm password"), widget=forms.PasswordInput(attrs={**FC, "autocomplete": "new-password"}))
    accept_terms = forms.BooleanField(label=_("I accept the terms and conditions and the privacy policy"),
                                      widget=forms.CheckboxInput(attrs={"class": "form-check-input"}))

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email=email).exists():
            raise ValidationError(_("An account with this email already exists."))
        return email

    def clean_mobile_number(self):
        return normalize_pk_mobile(self.cleaned_data["mobile_number"])

    def clean(self):
        data = super().clean()
        p1, p2 = data.get("password1"), data.get("password2")
        if p1 and p2 and p1 != p2:
            self.add_error("password2", _("Passwords do not match."))
        if p1:
            try:
                password_validation.validate_password(p1, User(email=data.get("email", ""),
                                                                full_name=data.get("full_name", "")))
            except ValidationError as exc:
                self.add_error("password1", exc)
        if data.get("account_type") in ("PROPERTY_DEALER", "LEGAL_OFFICER", "POLICE_OFFICER") and \
                not data.get("license_or_service_number"):
            self.add_error("license_or_service_number", _("Required for professional accounts."))
        return data


class LoginForm(forms.Form):
    email = forms.EmailField(label=_("Email address"), widget=forms.EmailInput(attrs={**FC, "autocomplete": "username"}))
    password = forms.CharField(label=_("Password"), widget=forms.PasswordInput(attrs={**FC, "autocomplete": "current-password"}))


class OTPForm(forms.Form):
    code = forms.RegexField(label=_("One-time code"), regex=r"^\d{6}$",
                            widget=forms.TextInput(attrs={"class": "form-control otp-input", "inputmode": "numeric",
                                                          "autocomplete": "one-time-code", "maxlength": 6}))


class ProfileForm(forms.ModelForm):
    full_name = forms.CharField(label=_("Full name"), max_length=150, widget=forms.TextInput(attrs=FC))
    preferred_language = forms.ChoiceField(label=_("Preferred language"), choices=[("en", "English"), ("ur", "اردو")],
                                           widget=forms.Select(attrs=FS))

    class Meta:
        model = UserProfile
        fields = ["father_or_husband_name", "gender", "address", "city", "district",
                  "show_contact_to_counterparties", "receive_email", "receive_sms"]
        widgets = {"father_or_husband_name": forms.TextInput(attrs=FC), "gender": forms.Select(attrs=FS),
                   "address": forms.TextInput(attrs=FC), "city": forms.TextInput(attrs=FC),
                   "district": forms.Select(attrs=FS),
                   "show_contact_to_counterparties": forms.CheckboxInput(attrs={"class": "form-check-input"}),
                   "receive_email": forms.CheckboxInput(attrs={"class": "form-check-input"}),
                   "receive_sms": forms.CheckboxInput(attrs={"class": "form-check-input"})}


class MobileChangeForm(forms.Form):
    mobile_number = forms.CharField(label=_("New mobile number"), widget=forms.TextInput(attrs=FC))

    def clean_mobile_number(self):
        return normalize_pk_mobile(self.cleaned_data["mobile_number"])


class IdentityForm(forms.Form):
    document_type = forms.ChoiceField(label=_("Document type"), widget=forms.Select(attrs=FS), choices=[
        ("CNIC", _("CNIC")), ("SNIC", _("Smart NIC")), ("NICOP", _("NICOP")), ("POC", _("Pakistan Origin Card")),
        ("PASSPORT", _("Passport (foreign national)"))])
    identity_number = forms.CharField(label=_("Identity number"), help_text=_("CNIC format XXXXX-XXXXXXX-X"),
                                      widget=forms.TextInput(attrs={**FC, "autocomplete": "off"}))
    name_on_document = forms.CharField(label=_("Name exactly as on the document"), widget=forms.TextInput(attrs=FC))
    date_of_birth = forms.DateField(label=_("Date of birth (only if required)"), required=False,
                                    widget=forms.DateInput(attrs={**FC, "type": "date"}))


class DocumentUploadForm(forms.Form):
    file = forms.FileField(label=_("File (PDF, JPG or PNG, max 5 MB)"),
                           widget=forms.ClearableFileInput(attrs={"class": "form-control",
                                                                  "accept": ".pdf,.jpg,.jpeg,.png"}))
