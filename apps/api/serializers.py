"""API serializers. Read serializers expose only what the caller's relationship allows; identity numbers are never
returned except masked. Write serializers only validate shape - business rules live in the service layer."""
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers

from apps.accounts.models import User, UserProfile
from apps.accounts.roles import SELF_REGISTRABLE
from apps.agreements.models import AgreementTerms, AgreementVersion, RentalAgreement
from apps.notifications.models import Notification
from apps.properties.models import Property, PropertyUnit
from apps.registrations.models import PoliceRegistrationRequest


# ---------------------------------------------------------------- auth
class RegisterSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=150)
    email = serializers.EmailField()
    mobile_number = serializers.CharField(max_length=20)
    password = serializers.CharField(write_only=True, min_length=10, style={"input_type": "password"})
    account_type = serializers.ChoiceField(choices=sorted(SELF_REGISTRABLE))
    accepted_terms = serializers.BooleanField()

    def validate_password(self, value):
        from django.contrib.auth.password_validation import validate_password

        validate_password(value)
        return value


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, style={"input_type": "password"})


class OTPVerifySerializer(serializers.Serializer):
    purpose = serializers.ChoiceField(choices=["login_mfa", "mobile"])
    code = serializers.RegexField(r"^\d{6}$", required=False, allow_blank=True)
    mfa_token = serializers.CharField(required=False, allow_blank=True)


class EmailVerifySerializer(serializers.Serializer):
    token = serializers.CharField(required=False, allow_blank=True,
                                  help_text="Token from the verification e-mail. Omit to resend the e-mail.")


class PasswordResetSerializer(serializers.Serializer):
    email = serializers.EmailField(required=False)
    uid = serializers.CharField(required=False)
    token = serializers.CharField(required=False)
    new_password = serializers.CharField(required=False, write_only=True)


class LogoutSerializer(serializers.Serializer):
    refresh = serializers.CharField()


class TokenPairSerializer(serializers.Serializer):
    access = serializers.CharField()
    refresh = serializers.CharField()


# ---------------------------------------------------------------- profile
class ProfileSerializer(serializers.ModelSerializer):
    roles = serializers.SerializerMethodField()
    email_verified = serializers.SerializerMethodField()
    mobile_verified = serializers.SerializerMethodField()
    mobile_number = serializers.CharField(source="masked_mobile", read_only=True)
    identity_status = serializers.SerializerMethodField()
    city = serializers.CharField(source="profile.city", required=False, allow_blank=True)
    address = serializers.CharField(source="profile.address", required=False, allow_blank=True)
    receive_sms = serializers.BooleanField(source="profile.receive_sms", required=False)
    receive_email = serializers.BooleanField(source="profile.receive_email", required=False)

    class Meta:
        model = User
        fields = ["id", "email", "full_name", "mobile_number", "preferred_language", "roles", "email_verified",
                  "mobile_verified", "identity_status", "mfa_required", "is_demo_account", "city", "address",
                  "receive_sms", "receive_email"]
        read_only_fields = ["id", "email", "roles", "mfa_required", "is_demo_account"]

    def get_roles(self, obj) -> list[str]:
        return sorted(obj.approved_role_codes())

    def get_email_verified(self, obj) -> bool:
        return bool(obj.email_verified_at)

    def get_mobile_verified(self, obj) -> bool:
        return bool(obj.mobile_verified_at)

    def get_identity_status(self, obj) -> str:
        ident = getattr(obj, "identity", None)
        return ident.status if ident else "NOT_SUBMITTED"

    def update(self, instance, validated_data):
        profile_data = validated_data.pop("profile", {})
        for k in ("full_name", "preferred_language"):
            if k in validated_data:
                setattr(instance, k, validated_data[k])
        instance.save()
        profile, _created = UserProfile.objects.get_or_create(user=instance)
        for k, v in profile_data.items():
            setattr(profile, k, v)
        profile.save()
        return instance


class IdentitySubmitSerializer(serializers.Serializer):
    document_type = serializers.ChoiceField(choices=["CNIC", "SNIC", "NICOP", "POC", "PASSPORT"])
    identity_number = serializers.CharField(max_length=30, write_only=True)
    name_on_document = serializers.CharField(max_length=150)
    date_of_birth = serializers.DateField(required=False, allow_null=True)
    cnic_front = serializers.FileField(required=False)
    cnic_back = serializers.FileField(required=False)
    alt_document = serializers.FileField(required=False, help_text="For passport / non-NIC documents.")
    submit = serializers.BooleanField(default=True, help_text="Submit for verification after saving.")


# ---------------------------------------------------------------- properties
class UnitSerializer(serializers.ModelSerializer):
    class Meta:
        model = PropertyUnit
        fields = ["id", "label", "floor", "description", "bedrooms", "occupancy", "allows_shared_tenancy", "is_active"]
        read_only_fields = ["id", "occupancy", "is_active"]


class PropertySerializer(serializers.ModelSerializer):
    units = UnitSerializer(many=True, read_only=True)
    police_station_name = serializers.CharField(source="police_station.name", read_only=True, default=None)
    district_name = serializers.CharField(source="district.name", read_only=True)
    unit_labels = serializers.ListField(child=serializers.CharField(max_length=60), write_only=True, required=False)

    class Meta:
        model = Property
        fields = ["id", "reference", "title", "category", "ownership_type", "province", "district", "district_name",
                  "tehsil", "city", "area", "house_number", "street_number", "complete_address", "postal_code",
                  "police_station", "police_station_name", "ownership_document_reference", "verification_status",
                  "is_active", "units", "unit_labels"]
        read_only_fields = ["id", "reference", "police_station", "verification_status", "is_active"]

    def validate(self, data):
        tehsil, district = data.get("tehsil"), data.get("district")
        if tehsil and district and tehsil.district_id != district.pk:
            raise serializers.ValidationError({"tehsil": _("The tehsil does not belong to the district.")})
        return data


# ---------------------------------------------------------------- agreements
class TermsSerializer(serializers.ModelSerializer):
    class Meta:
        model = AgreementTerms
        exclude = ["id", "version", "created_at", "updated_at"]
        read_only_fields = ["currency"]

    def validate(self, data):
        s, e = data.get("start_date"), data.get("end_date")
        if s and e and e <= s:
            raise serializers.ValidationError({"end_date": _("The end date must be after the start date.")})
        return data


class VersionSerializer(serializers.ModelSerializer):
    class Meta:
        model = AgreementVersion
        fields = ["id", "version_number", "status", "content_hash", "change_summary", "locked_at", "superseded_at",
                  "created_at"]


class PartySerializer(serializers.Serializer):
    id = serializers.UUIDField()
    role = serializers.CharField()
    display_name = serializers.CharField()
    status = serializers.CharField()
    is_signatory = serializers.BooleanField()


class AgreementListSerializer(serializers.ModelSerializer):
    property_reference = serializers.CharField(source="property.reference", read_only=True)
    location = serializers.CharField(source="property.public_location", read_only=True)
    unit_label = serializers.CharField(source="unit.label", read_only=True)

    class Meta:
        model = RentalAgreement
        fields = ["id", "reference", "status", "legal_status", "registration_status", "property_reference",
                  "location", "unit_label", "language", "start_date", "end_date", "created_at", "updated_at"]


class AgreementDetailSerializer(AgreementListSerializer):
    current_version = VersionSerializer(read_only=True)
    terms = serializers.SerializerMethodField()
    parties = serializers.SerializerMethodField()
    police_station_name = serializers.CharField(source="police_station.name", read_only=True, default=None)
    your_relation = serializers.SerializerMethodField()

    class Meta(AgreementListSerializer.Meta):
        fields = AgreementListSerializer.Meta.fields + ["current_version", "terms", "parties", "police_station_name",
                                                        "renewal_of", "submitted_at", "activated_at", "closed_at",
                                                        "status_reason", "your_relation"]

    def get_terms(self, obj) -> dict:
        v = obj.current_version
        return TermsSerializer(v.terms).data if v and hasattr(v, "terms") else None

    def get_parties(self, obj) -> list[dict]:
        return PartySerializer(obj.parties.exclude(status="REMOVED"), many=True).data

    def get_your_relation(self, obj) -> str:
        return self.context.get("relation")


class AgreementCreateSerializer(serializers.Serializer):
    unit = serializers.PrimaryKeyRelatedField(queryset=PropertyUnit.objects.select_related("property"))
    language = serializers.ChoiceField(choices=["en", "ur"], default="en")
    landlord_email = serializers.EmailField(required=False, help_text="Dealers only: the landlord's registered e-mail.")
    terms = TermsSerializer()


class InviteSerializer(serializers.Serializer):
    email = serializers.EmailField()
    full_name = serializers.CharField(max_length=150)
    role = serializers.ChoiceField(choices=["TENANT", "CO_TENANT"], default="TENANT")


class AcceptSerializer(serializers.Serializer):
    invitation_token = serializers.CharField(required=False, allow_blank=True,
                                             help_text="Join an agreement with the token from the invitation link. "
                                                       "Omit to accept the proposed terms of the current version.")


class CorrectionSerializer(serializers.Serializer):
    note = serializers.CharField(max_length=1500)


class ConsentSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=["send_code", "confirm"])
    version_id = serializers.UUIDField(required=False)
    content_hash = serializers.RegexField(r"^[0-9a-f]{64}$", required=False)
    code = serializers.RegexField(r"^\d{6}$", required=False)
    accept_statement = serializers.BooleanField(required=False, default=False)
    typed_signature = serializers.CharField(max_length=150, required=False, allow_blank=True)


class RenewSerializer(serializers.Serializer):
    proposed_end_date = serializers.DateField()
    proposed_monthly_rent = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=1)
    notes = serializers.CharField(max_length=1000, required=False, allow_blank=True)


class TerminateSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=1500)
    intended_vacation_date = serializers.DateField()
    notice_date = serializers.DateField(required=False)


class GeneratedDocumentSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    doc_type = serializers.CharField()
    language = serializers.CharField()
    sha256 = serializers.CharField()
    status = serializers.CharField()
    is_demonstration = serializers.BooleanField()
    version_number = serializers.IntegerField(source="version.version_number")
    created_at = serializers.DateTimeField()
    download_url = serializers.SerializerMethodField()

    def get_download_url(self, obj) -> str:
        return self.context["link"](obj)


# ---------------------------------------------------------------- verification / registration
class DecisionSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(choices=["START_REVIEW", "APPROVE", "REJECT", "REQUEST_CORRECTION"])
    reason = serializers.CharField(max_length=1500, required=False, allow_blank=True, default="")
    legal_reference = serializers.CharField(max_length=80, required=False, allow_blank=True, default="")
    notary_attested = serializers.BooleanField(required=False, default=False)
    official_reference = serializers.CharField(max_length=80, required=False, allow_blank=True, default="")


class VerificationRequestSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    kind = serializers.CharField()
    status = serializers.CharField()
    subject = serializers.CharField()
    submitted_at = serializers.DateTimeField(allow_null=True)
    assigned_to_you = serializers.BooleanField()


class RegistrationSerializer(serializers.ModelSerializer):
    agreement_reference = serializers.CharField(source="agreement.reference", read_only=True)
    police_station_name = serializers.CharField(source="police_station.name", read_only=True)
    version_number = serializers.IntegerField(source="version.version_number", read_only=True)
    content_hash = serializers.CharField(source="version.content_hash", read_only=True)
    location = serializers.CharField(source="agreement.property.public_location", read_only=True)

    class Meta:
        model = PoliceRegistrationRequest
        fields = ["id", "agreement", "agreement_reference", "version_number", "content_hash", "location",
                  "police_station_name", "status", "provider", "is_simulated", "registration_reference",
                  "submitted_at", "deadline_at", "decided_at"]


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = ["id", "code", "level", "title", "body", "link", "is_read", "read_at", "created_at"]
