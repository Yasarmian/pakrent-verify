"""REST API v1. Views are thin adapters: they validate shape with serializers, enforce authentication and object
scoping, and call the same service functions the web UI uses. No business rule is implemented here."""
from django.conf import settings
from django.contrib.auth.forms import PasswordResetForm, SetPasswordForm
from django.contrib.auth.tokens import default_token_generator
from django.db import transaction
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils.http import urlsafe_base64_decode
from django.utils.translation import gettext as _
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema, inline_serializer
from rest_framework import generics, serializers as s, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenRefreshView

from apps.accounts import services as account_services
from apps.accounts.models import OTPChallenge, User
from apps.accounts.views import demo_code_visible
from apps.agreements import lifecycle, services as agreement_services
from apps.agreements.models import RentalAgreement
from apps.audit import services as audit
from apps.consents import services as consent_services
from apps.core import authz
from apps.core.api import error_response, idempotent
from apps.core.exceptions import AuthorizationError, DomainError
from apps.documents import generation
from apps.documents import services as document_services
from apps.documents.models import GeneratedDocument
from apps.identities import services as identity_services
from apps.identities.models import IdentityVerificationRequest
from apps.jurisdictions.services import district_ids_for, station_ids_for
from apps.notifications.models import Notification
from apps.notifications.services import mark_read
from apps.properties import services as property_services
from apps.properties.models import PropertyVerificationRequest
from apps.registrations.models import PoliceRegistrationRequest
from apps.registrations.services import decide_registration
from apps.verification import legal as legal_services
from apps.verification.models import LegalVerificationRequest
from apps.verification.services import OPEN, decide_identity, decide_property

from . import serializers as ser
from .permissions import HasRole


def _tokens(user):
    refresh = RefreshToken.for_user(user)
    return {"access": str(refresh.access_token), "refresh": str(refresh)}


class AuthThrottled:
    throttle_scope = "auth"


# ====================================================================== authentication
class RegisterView(AuthThrottled, APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(request=ser.RegisterSerializer, responses={201: ser.ProfileSerializer}, tags=["auth"])
    def post(self, request):
        data = ser.RegisterSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        with transaction.atomic():
            user = account_services.register_user(**data.validated_data, request=request)
        body = ser.ProfileSerializer(user).data
        body["next_step"] = "Verify your e-mail (link sent) and mobile number (POST /api/v1/auth/verify-otp/)."
        return Response(body, status=status.HTTP_201_CREATED)


class LoginView(AuthThrottled, APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(request=ser.LoginSerializer, tags=["auth"], responses={
        200: ser.TokenPairSerializer,
        202: inline_serializer("MFARequired", {"mfa_required": s.BooleanField(), "mfa_token": s.CharField()})})
    def post(self, request):
        data = ser.LoginSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        user = account_services.check_credentials(request, data.validated_data["email"], data.validated_data["password"])
        if account_services.needs_mfa(user):
            _c, code = account_services.issue_otp(user, OTPChallenge.Purpose.LOGIN_MFA,
                                                 channel="sms" if user.mobile_number else "email")
            body = {"mfa_required": True, "mfa_token": account_services.make_mfa_token(user),
                    "next_step": "POST /api/v1/auth/verify-otp/ with purpose=login_mfa, mfa_token and code."}
            if demo_code_visible(user):
                body["demo_code"] = code  # DEMO_MODE + fictional account only
            return Response(body, status=status.HTTP_202_ACCEPTED)
        account_services.record_successful_login(user, request, method="api-password")
        return Response(_tokens(user))


class VerifyOTPView(APIView):
    """purpose=login_mfa: exchange mfa_token + code for tokens (no auth).
    purpose=mobile: authenticated; omit `code` to send a code, include it to confirm the mobile number."""

    permission_classes = [AllowAny]
    throttle_scope = "otp"

    @extend_schema(request=ser.OTPVerifySerializer, tags=["auth"], responses=OpenApiTypes.OBJECT)
    def post(self, request):
        data = ser.OTPVerifySerializer(data=request.data)
        data.is_valid(raise_exception=True)
        d = data.validated_data
        if d["purpose"] == "login_mfa":
            if not d.get("mfa_token") or not d.get("code"):
                return error_response(_("mfa_token and code are required."))
            user = account_services.read_mfa_token(d["mfa_token"])
            account_services.verify_otp(user, OTPChallenge.Purpose.LOGIN_MFA, d["code"], request=request)
            account_services.record_successful_login(user, request, method="api-password+otp")
            return Response(_tokens(user))
        if not request.user.is_authenticated:
            return error_response(_("Authentication required."), "not_authenticated", status.HTTP_401_UNAUTHORIZED)
        if not d.get("code"):
            _c, code = account_services.issue_otp(request.user, OTPChallenge.Purpose.MOBILE_VERIFY, channel="sms")
            body = {"sent": True, "to": request.user.masked_mobile}
            if demo_code_visible(request.user):
                body["demo_code"] = code
            return Response(body, status=status.HTTP_202_ACCEPTED)
        account_services.confirm_mobile(request.user, d["code"], request=request)
        return Response({"mobile_verified": True})


class VerifyEmailView(APIView):
    permission_classes = [AllowAny]
    throttle_scope = "otp"

    @extend_schema(request=ser.EmailVerifySerializer, tags=["auth"], responses=OpenApiTypes.OBJECT)
    def post(self, request):
        data = ser.EmailVerifySerializer(data=request.data)
        data.is_valid(raise_exception=True)
        token = data.validated_data.get("token")
        if token:
            account_services.confirm_email_token(token, request=request)
            return Response({"email_verified": True})
        if not request.user.is_authenticated:
            return error_response(_("Provide a token, or authenticate to resend the e-mail."))
        account_services.send_email_verification(request.user)
        return Response({"sent": True}, status=status.HTTP_202_ACCEPTED)


class PasswordResetView(AuthThrottled, APIView):
    """{email} sends a reset e-mail (always 202, never reveals whether the account exists).
    {uid, token, new_password} sets the new password and revokes every session and refresh token."""

    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(request=ser.PasswordResetSerializer, tags=["auth"], responses=OpenApiTypes.OBJECT)
    def post(self, request):
        data = ser.PasswordResetSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        d = data.validated_data
        if d.get("uid") and d.get("token"):
            try:
                user = User.objects.get(pk=urlsafe_base64_decode(d["uid"]).decode())
            except (User.DoesNotExist, ValueError, TypeError, UnicodeDecodeError):
                user = None
            if user is None or not default_token_generator.check_token(user, d["token"]):
                return error_response(_("The reset link is invalid or has expired."), "invalid_token")
            form = SetPasswordForm(user, {"new_password1": d.get("new_password", ""),
                                          "new_password2": d.get("new_password", "")})
            if not form.is_valid():
                return error_response(_("Password rejected."), "invalid", details=form.errors.get_json_data())
            form.save()
            account_services.revoke_all_sessions(user)
            audit.record("auth.password_reset", actor=user, target=user, request=request)
            return Response({"password_reset": True})
        if d.get("email"):
            form = PasswordResetForm({"email": d["email"]})
            if form.is_valid():
                form.save(request=request, use_https=request.is_secure(),
                          subject_template_name="accounts/password_reset_subject.txt",
                          email_template_name="accounts/password_reset_email.txt")
            return Response({"sent_if_account_exists": True}, status=status.HTTP_202_ACCEPTED)
        return error_response(_("Provide an email, or uid + token + new_password."))


class LogoutView(APIView):
    @extend_schema(request=ser.LogoutSerializer, tags=["auth"], responses={204: None})
    def post(self, request):
        data = ser.LogoutSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            token = RefreshToken(data.validated_data["refresh"])
            if str(token["user_id"]) != str(request.user.pk):
                raise AuthorizationError(_("This token belongs to another account."))
            token.blacklist()
        except TokenError:
            return error_response(_("Invalid refresh token."), "invalid_token")
        audit.record("auth.logout", actor=request.user, target=request.user, request=request,
                     metadata={"channel": "api"})
        return Response(status=status.HTTP_204_NO_CONTENT)


class RefreshView(AuthThrottled, TokenRefreshView):
    """Rotating refresh tokens; the old refresh token is blacklisted. Suspended or locked users are refused."""

    @extend_schema(tags=["auth"], responses=OpenApiTypes.OBJECT)
    def post(self, request, *args, **kwargs):
        try:
            token = RefreshToken(request.data.get("refresh", ""))
            user = User.objects.filter(pk=token["user_id"]).first()
        except TokenError:
            user = None
        if user is not None and (user.is_suspended or not user.is_active):
            return error_response(_("Account is not active."), "account_inactive", status.HTTP_401_UNAUTHORIZED)
        return super().post(request, *args, **kwargs)


# ====================================================================== profile
class ProfileView(generics.RetrieveUpdateAPIView):
    serializer_class = ser.ProfileSerializer
    http_method_names = ["get", "patch"]

    def get_object(self):
        return self.request.user

    @extend_schema(tags=["profile"], responses=OpenApiTypes.OBJECT)
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    @extend_schema(tags=["profile"], responses=OpenApiTypes.OBJECT)
    def patch(self, request, *args, **kwargs):
        resp = super().patch(request, *args, **kwargs)
        audit.record("profile.updated", actor=request.user, target=request.user, request=request,
                     metadata={"fields": sorted(request.data.keys())[:10], "channel": "api"})
        return resp


class IdentityVerificationView(APIView):
    @extend_schema(request={"multipart/form-data": ser.IdentitySubmitSerializer}, tags=["profile"], responses=OpenApiTypes.OBJECT)
    def post(self, request):
        from apps.documents.services import store_document

        data = ser.IdentitySubmitSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        d = data.validated_data
        with transaction.atomic():
            ident = identity_services.save_identity(request.user, document_type=d["document_type"],
                                                    identity_number=d["identity_number"],
                                                    name_on_document=d["name_on_document"],
                                                    date_of_birth=d.get("date_of_birth"), request=request)
            for field, category in (("cnic_front", "CNIC_FRONT"), ("cnic_back", "CNIC_BACK"),
                                    ("alt_document", "ALT_IDENTITY")):
                if d.get(field):
                    current = ident.documents.filter(category=category, is_current=True).first()
                    store_document(d[field], category=category, uploaded_by=request.user, request=request,
                                   supersedes=current, identity=ident)
        result = {"identity_status": ident.status, "masked_number": ident.masked_number}
        if d.get("submit"):
            vreq = identity_services.submit_identity_verification(request.user, request=request)
            result.update(identity_status=vreq.status, request_id=str(vreq.pk), method=vreq.method,
                          simulated=vreq.is_simulated)
        return Response(result, status=status.HTTP_202_ACCEPTED)


# ====================================================================== properties
class PropertyListCreate(generics.ListCreateAPIView):
    @staticmethod
    def _fake_queryset():
        from apps.properties.models import Property

        return Property.objects.none()

    serializer_class = ser.PropertySerializer
    filterset_fields = ["district", "verification_status", "category"]
    search_fields = ["reference", "title", "area"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return self._fake_queryset()
        return authz.property_queryset(self.request.user).select_related("district", "police_station").prefetch_related(
            "units").order_by("-created_at")

    @extend_schema(tags=["properties"], responses=OpenApiTypes.OBJECT)
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    @extend_schema(tags=["properties"], responses=OpenApiTypes.OBJECT)
    def post(self, request, *args, **kwargs):
        if not request.user.has_role("LANDLORD"):
            raise AuthorizationError(_("Only landlords can register properties."))
        data = self.get_serializer(data=request.data)
        data.is_valid(raise_exception=True)
        fields = dict(data.validated_data)
        labels = fields.pop("unit_labels", None)
        prop = property_services.create_property(request.user, unit_labels=labels, request=request, **fields)
        return Response(self.get_serializer(prop).data, status=status.HTTP_201_CREATED)


class PropertyDetail(generics.RetrieveUpdateAPIView):
    serializer_class = ser.PropertySerializer
    http_method_names = ["get", "patch"]

    def get_queryset(self):
        return authz.property_queryset(self.request.user)

    @extend_schema(tags=["properties"], responses=OpenApiTypes.OBJECT)
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    @extend_schema(tags=["properties"], responses=OpenApiTypes.OBJECT)
    def patch(self, request, *args, **kwargs):
        prop = self.get_object()
        data = self.get_serializer(prop, data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        fields = {k: v for k, v in data.validated_data.items() if k != "unit_labels"}
        prop = property_services.update_property(request.user, prop, request=request, **fields)
        return Response(self.get_serializer(prop).data)


class PropertyUnits(APIView):
    def _prop(self, request, pk):
        return get_object_or_404(authz.property_queryset(request.user), pk=pk)

    @extend_schema(tags=["properties"], responses=ser.UnitSerializer(many=True))
    def get(self, request, pk):
        return Response(ser.UnitSerializer(self._prop(request, pk).units.all(), many=True).data)

    @extend_schema(tags=["properties"], request=ser.UnitSerializer, responses={201: ser.UnitSerializer})
    def post(self, request, pk):
        data = ser.UnitSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        unit = property_services.add_unit(request.user, self._prop(request, pk), request=request, **data.validated_data)
        return Response(ser.UnitSerializer(unit).data, status=status.HTTP_201_CREATED)


class PropertyVerification(APIView):
    @extend_schema(tags=["properties"], request=None, responses=OpenApiTypes.OBJECT)
    @idempotent("property.verification")
    def post(self, request, pk):
        prop = get_object_or_404(authz.property_queryset(request.user), pk=pk)
        req = property_services.submit_property_verification(request.user, prop, request=request)
        return Response({"request_id": str(req.pk), "status": req.status}, status=status.HTTP_202_ACCEPTED)


# ====================================================================== agreements
def _agreement(request, pk, allowed=None):
    """Load an agreement the caller may see; 404 otherwise (never confirm existence)."""
    agreement = get_object_or_404(authz.agreement_queryset(request.user).select_related(
        "property", "unit", "current_version", "police_station"), pk=pk)
    rel = authz.agreement_relation(request.user, agreement)
    if allowed is not None and rel not in allowed:
        raise AuthorizationError(_("You are not allowed to perform this action on this agreement."))
    return agreement, rel


def _detail(request, agreement):
    agreement.refresh_from_db()
    return ser.AgreementDetailSerializer(agreement, context={
        "request": request, "relation": authz.agreement_relation(request.user, agreement)}).data


class AgreementListCreate(generics.ListCreateAPIView):
    @staticmethod
    def _fake_queryset():
        return RentalAgreement.objects.none()

    filterset_fields = ["status", "registration_status", "legal_status"]
    search_fields = ["reference", "property__reference"]
    ordering_fields = ["created_at", "updated_at", "start_date", "end_date"]

    def get_serializer_class(self):
        return ser.AgreementCreateSerializer if self.request.method == "POST" else ser.AgreementListSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return self._fake_queryset()
        return authz.agreement_queryset(self.request.user).select_related("property", "unit").order_by("-updated_at")

    @extend_schema(tags=["agreements"], responses=OpenApiTypes.OBJECT)
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    @extend_schema(tags=["agreements"], request=ser.AgreementCreateSerializer,
                   responses={201: ser.AgreementDetailSerializer})
    @idempotent("agreement.create")
    def post(self, request, *args, **kwargs):
        data = ser.AgreementCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        d = data.validated_data
        landlord = None
        if d.get("landlord_email"):
            landlord = User.objects.filter(email__iexact=d["landlord_email"]).first()
            if landlord is None:
                return error_response(_("No landlord with this e-mail."), "not_found", status.HTTP_404_NOT_FOUND)
        terms = dict(d["terms"], currency="PKR")
        with transaction.atomic():
            agreement = agreement_services.create_agreement(request.user, unit=d["unit"], terms=terms,
                                                            landlord=landlord, language=d["language"],
                                                            request=request)
        return Response(_detail(request, agreement), status=status.HTTP_201_CREATED)


class AgreementDetail(APIView):
    @extend_schema(tags=["agreements"], responses=ser.AgreementDetailSerializer)
    def get(self, request, pk):
        agreement, _rel = _agreement(request, pk)
        return Response(_detail(request, agreement))

    @extend_schema(tags=["agreements"], request=ser.TermsSerializer(partial=True),
                   responses=ser.AgreementDetailSerializer,
                   description="Update draft terms (landlord/dealer, DRAFT or CORRECTION_REQUESTED only).")
    def patch(self, request, pk):
        agreement, _rel = _agreement(request, pk, {"landlord", "dealer"})
        data = ser.TermsSerializer(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        agreement_services.update_terms(request.user, agreement, dict(data.validated_data), request=request)
        return Response(_detail(request, agreement))


class AgreementInvite(APIView):
    @extend_schema(tags=["agreements"], request=ser.InviteSerializer, responses=OpenApiTypes.OBJECT)
    @idempotent("agreement.invite")
    def post(self, request, pk):
        agreement, _rel = _agreement(request, pk, {"landlord", "dealer"})
        data = ser.InviteSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        party, _token = agreement_services.invite_tenant(request.user, agreement, request=request,
                                                         **data.validated_data)
        # The invitation token is delivered only by e-mail to the invitee, never returned to the inviter.
        return Response({"party_id": str(party.pk), "status": party.status}, status=status.HTTP_201_CREATED)


class AgreementAccept(APIView):
    """With invitation_token: join the agreement as the invited tenant. Without: accept the proposed terms."""

    @extend_schema(tags=["agreements"], request=ser.AcceptSerializer, responses=ser.AgreementDetailSerializer)
    @idempotent("agreement.accept")
    def post(self, request, pk):
        data = ser.AcceptSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        token = data.validated_data.get("invitation_token")
        if token:
            agreement = agreement_services.accept_invitation(request.user, token, request=request)
            if str(agreement.pk) != str(pk):
                raise Http404
            return Response(_detail(request, agreement))
        agreement, _rel = _agreement(request, pk, {"party"})
        agreement_services.accept_terms(request.user, agreement, request=request)
        return Response(_detail(request, agreement))


class AgreementRequestCorrection(APIView):
    @extend_schema(tags=["agreements"], request=ser.CorrectionSerializer, responses=OpenApiTypes.OBJECT)
    def post(self, request, pk):
        agreement, _rel = _agreement(request, pk, {"party", "landlord"})
        data = ser.CorrectionSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        agreement_services.request_correction(request.user, agreement, data.validated_data["note"], request=request)
        return Response(_detail(request, agreement))


class AgreementConsent(APIView):
    """Two steps: action=send_code issues an OTP bound to the current version hash; action=confirm with
    version_id, content_hash, code and accept_statement=true records the consent. Send an Idempotency-Key."""

    throttle_scope = "consent"

    @extend_schema(tags=["agreements"], request=ser.ConsentSerializer, responses=OpenApiTypes.OBJECT)
    @idempotent("agreement.consent")
    def post(self, request, pk):
        agreement, _rel = _agreement(request, pk, {"landlord", "party"})
        data = ser.ConsentSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        d = data.validated_data
        version = agreement.current_version
        if d["action"] == "send_code":
            _c, code = consent_services.start_consent(request.user, agreement, request=request)
            body = {"sent": True, "version_id": str(version.pk), "content_hash": version.content_hash,
                    "statement": consent_services.consent_statement(agreement, version)}
            if demo_code_visible(request.user):
                body["demo_code"] = code
            return Response(body, status=status.HTTP_202_ACCEPTED)
        missing = [f for f in ("version_id", "content_hash", "code") if not d.get(f)]
        if missing:
            return error_response(_("Missing fields."), details={f: ["required"] for f in missing})
        record = consent_services.give_consent(
            request.user, agreement, version_id=d["version_id"], content_hash=d["content_hash"], otp_code=d["code"],
            accepted_statement=d.get("accept_statement", False), typed_signature=d.get("typed_signature", ""),
            idempotency_key=request.headers.get("Idempotency-Key", ""), request=request)
        return Response({"receipt_number": record.receipt_number, "version_number": version.version_number,
                         "content_hash": version.content_hash, "agreement": _detail(request, agreement)},
                        status=status.HTTP_201_CREATED)


class AgreementSubmit(APIView):
    @extend_schema(tags=["agreements"], request=None, responses=ser.AgreementDetailSerializer)
    @idempotent("agreement.submit")
    def post(self, request, pk):
        agreement, _rel = _agreement(request, pk, {"landlord", "dealer"})
        if agreement.status == "DRAFT":
            agreement_services.send_for_review(request.user, agreement, request=request)
        else:
            agreement_services.submit_application(request.user, agreement, request=request)
        return Response(_detail(request, agreement))


class AgreementVersions(APIView):
    @extend_schema(tags=["agreements"], responses=ser.VersionSerializer(many=True))
    def get(self, request, pk):
        agreement, _rel = _agreement(request, pk)
        return Response(ser.VersionSerializer(agreement.versions.order_by("-version_number"), many=True).data)


class AgreementDocument(APIView):
    @extend_schema(tags=["agreements"], responses=ser.GeneratedDocumentSerializer(many=True),
                   description="Generated PDFs with short-lived (5 minute), user-bound download URLs.")
    def get(self, request, pk):
        agreement, _rel = _agreement(request, pk)
        docs = [d for d in agreement.generated_documents.select_related("version").order_by("-created_at")
                if authz.can_access_generated_document(request.user, d)]

        def link(doc):
            token = document_services.issue_download_token(request.user, doc)
            return request.build_absolute_uri(reverse("api:download", args=[token]))

        return Response(ser.GeneratedDocumentSerializer(docs, many=True, context={"link": link}).data)


class DocumentDownload(APIView):
    @extend_schema(tags=["agreements"], responses={(200, "application/pdf"): bytes})
    def get(self, request, token):
        from apps.documents.views import serve_document

        try:
            doc = document_services.resolve_download_token(token, request.user)
            ok = (authz.can_access_generated_document(request.user, doc) if isinstance(doc, GeneratedDocument)
                  else authz.can_access_stored_document(request.user, doc))
            if not ok:
                raise Http404
            document_services.assert_downloadable(doc)
        except DomainError as exc:
            raise Http404 from exc
        return serve_document(request, doc)


class AgreementRenew(APIView):
    @extend_schema(tags=["agreements"], request=ser.RenewSerializer, responses=OpenApiTypes.OBJECT)
    @idempotent("agreement.renew")
    def post(self, request, pk):
        agreement, _rel = _agreement(request, pk, {"landlord", "party"})
        data = ser.RenewSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        rr = lifecycle.request_renewal(request.user, agreement, request=request, **data.validated_data)
        return Response({"renewal_request_id": str(rr.pk), "status": rr.status}, status=status.HTTP_201_CREATED)


class AgreementTerminate(APIView):
    @extend_schema(tags=["agreements"], request=ser.TerminateSerializer, responses=OpenApiTypes.OBJECT)
    @idempotent("agreement.terminate")
    def post(self, request, pk):
        agreement, _rel = _agreement(request, pk, {"landlord", "party"})
        data = ser.TerminateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        tr = lifecycle.request_termination(request.user, agreement, request=request, **data.validated_data)
        return Response({"termination_request_id": str(tr.pk), "status": tr.status}, status=status.HTTP_201_CREATED)


# ====================================================================== verification (legal officers)
def _verification_items(user):
    districts = district_ids_for(user, "LEGAL_OFFICER")
    mine = Q(assigned_officer=user) | Q(assigned_officer__isnull=True, district_id__in=districts)
    reviewer = Q(assigned_reviewer=user) | Q(assigned_reviewer__isnull=True)
    return {
        "legal": LegalVerificationRequest.objects.filter(mine).select_related("agreement"),
        "identity": IdentityVerificationRequest.objects.filter(reviewer).exclude(identity__user=user).select_related(
            "identity"),
        "property": PropertyVerificationRequest.objects.filter(reviewer).exclude(property__landlord=user)
        .select_related("property"),
    }


def _summarise(kind, obj, user):
    if kind == "legal":
        subject, assigned, when = obj.agreement.reference, obj.assigned_officer_id == user.pk, obj.submitted_at
    elif kind == "identity":
        subject, assigned, when = obj.identity.masked_number, obj.assigned_reviewer_id == user.pk, obj.created_at
    else:
        subject, assigned, when = obj.property.reference, obj.assigned_reviewer_id == user.pk, obj.created_at
    return {"id": obj.pk, "kind": kind, "status": obj.status, "subject": subject, "submitted_at": when,
            "assigned_to_you": assigned}


class VerificationRequestList(APIView):
    permission_classes = [IsAuthenticated, HasRole.of("LEGAL_OFFICER")]

    @extend_schema(tags=["verification"], responses=ser.VerificationRequestSerializer(many=True), parameters=[
        OpenApiParameter("kind", str, enum=["legal", "identity", "property"]),
        OpenApiParameter("state", str, enum=["open", "closed", "all"])])
    def get(self, request):
        items = _verification_items(request.user)
        kind = request.query_params.get("kind")
        state = request.query_params.get("state", "open")
        rows = []
        for k, qs in items.items():
            if kind and k != kind:
                continue
            if state == "open":
                qs = qs.filter(status__in=OPEN)
            elif state == "closed":
                qs = qs.exclude(status__in=OPEN)
            rows += [_summarise(k, o, request.user) for o in qs[:200]]
        rows.sort(key=lambda r: str(r["submitted_at"] or ""), reverse=True)
        return Response(ser.VerificationRequestSerializer(rows, many=True).data)


def _find_verification(user, pk):
    for kind, qs in _verification_items(user).items():
        obj = qs.filter(pk=pk).first()
        if obj:
            return kind, obj
    raise Http404


class VerificationRequestDetail(APIView):
    permission_classes = [IsAuthenticated, HasRole.of("LEGAL_OFFICER")]

    @extend_schema(tags=["verification"], responses=OpenApiTypes.OBJECT)
    def get(self, request, pk):
        kind, obj = _find_verification(request.user, pk)
        body = _summarise(kind, obj, request.user)
        if kind == "legal":
            v = obj.version
            body.update(agreement=_detail(request, obj.agreement), version_number=v.version_number,
                        content_hash=v.content_hash, notary_attestation_recorded=obj.notary_attestation_recorded)
        body["decisions"] = [{"decision": d.decision, "resulting_status": d.resulting_status, "reason": d.reason,
                              "created_at": d.created_at} for d in obj.decisions.order_by("created_at")]
        return Response(body)


class VerificationDecisionView(APIView):
    permission_classes = [IsAuthenticated, HasRole.of("LEGAL_OFFICER")]

    @extend_schema(tags=["verification"], request=ser.DecisionSerializer, responses=OpenApiTypes.OBJECT)
    @idempotent("verification.decision")
    def post(self, request, pk):
        kind, obj = _find_verification(request.user, pk)
        data = ser.DecisionSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        d = data.validated_data
        if kind == "legal":
            if obj.assigned_officer_id is None:
                LegalVerificationRequest.objects.filter(pk=obj.pk, assigned_officer__isnull=True).update(
                    assigned_officer=request.user)
                obj.refresh_from_db()
            legal_services.decide_legal(request.user, obj, d["decision"], reason=d["reason"],
                                        legal_reference=d["legal_reference"], notary_attested=d["notary_attested"],
                                        request=request)
        elif kind == "identity":
            decide_identity(request.user, obj, d["decision"], d["reason"], request=request)
        else:
            decide_property(request.user, obj, d["decision"], d["reason"], request=request)
        obj.refresh_from_db()
        return Response(_summarise(kind, obj, request.user))


class PublicVerifyView(APIView):
    """Public, rate-limited. Returns only non-sensitive facts (no names, CNICs, contact details or rent)."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = "verify"

    @extend_schema(tags=["verification"], auth=[], responses=OpenApiTypes.OBJECT)
    def get(self, request, token):
        import re

        from django.db.models import F
        from django.utils import timezone

        from apps.documents.models import DocumentVerificationToken

        if not re.fullmatch(r"[A-Za-z0-9_\-]{20,64}", token or ""):
            raise Http404
        tok = generation.lookup_token(token)
        if tok is None or not tok.is_active:
            audit.record("verify.lookup", outcome="FAILURE", request=request, metadata={"channel": "api"})
            raise Http404
        DocumentVerificationToken.objects.filter(pk=tok.pk).update(check_count=F("check_count") + 1,
                                                                     last_checked_at=timezone.now())
        return Response(generation.public_status(tok.document))


# ====================================================================== police registration
class RegistrationList(generics.ListAPIView):
    @staticmethod
    def _fake_queryset():
        return PoliceRegistrationRequest.objects.none()

    serializer_class = ser.RegistrationSerializer
    permission_classes = [IsAuthenticated, HasRole.of("POLICE_OFFICER")]
    filterset_fields = ["status", "is_simulated"]
    search_fields = ["agreement__reference"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return self._fake_queryset()
        return PoliceRegistrationRequest.objects.filter(police_station_id__in=station_ids_for(self.request.user)) \
            .select_related("agreement", "agreement__property", "police_station", "version").order_by("-submitted_at")

    @extend_schema(tags=["registrations"], responses=OpenApiTypes.OBJECT)
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)


def _registration(request, pk):
    req = PoliceRegistrationRequest.objects.select_related("agreement", "version", "police_station").filter(
        pk=pk).first()
    if req is None or req.police_station_id not in station_ids_for(request.user):
        if req is not None:
            audit.record("registration.access", actor=request.user, target=req.agreement, outcome="DENIED",
                         request=request, metadata={"channel": "api"})
        raise Http404
    return req


class RegistrationDetail(APIView):
    permission_classes = [IsAuthenticated, HasRole.of("POLICE_OFFICER")]

    @extend_schema(tags=["registrations"], responses=ser.RegistrationSerializer)
    def get(self, request, pk):
        req = _registration(request, pk)
        body = ser.RegistrationSerializer(req).data
        body["agreement_detail"] = _detail(request, req.agreement)
        return Response(body)


class RegistrationDecision(APIView):
    permission_classes = [IsAuthenticated, HasRole.of("POLICE_OFFICER")]
    forced_decision = None

    @extend_schema(tags=["registrations"], request=ser.DecisionSerializer, responses=ser.RegistrationSerializer)
    @idempotent("registration.decision")
    def post(self, request, pk):
        req = _registration(request, pk)
        payload = dict(request.data)
        if self.forced_decision:
            payload["decision"] = self.forced_decision
        data = ser.DecisionSerializer(data={k: (v[0] if isinstance(v, list) else v) for k, v in payload.items()})
        data.is_valid(raise_exception=True)
        d = data.validated_data
        decide_registration(request.user, req, d["decision"], reason=d["reason"],
                            official_reference=d["official_reference"], request=request)
        req.refresh_from_db()
        return Response(ser.RegistrationSerializer(req).data)


class RegistrationRequestCorrection(RegistrationDecision):
    forced_decision = "REQUEST_CORRECTION"


# ====================================================================== notifications
class NotificationList(generics.ListAPIView):
    @staticmethod
    def _fake_queryset():
        return Notification.objects.none()

    serializer_class = ser.NotificationSerializer
    filterset_fields = ["is_read", "level"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return self._fake_queryset()
        return Notification.objects.filter(recipient=self.request.user).order_by("-created_at")

    @extend_schema(tags=["notifications"], responses=OpenApiTypes.OBJECT)
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)


class NotificationRead(APIView):
    @extend_schema(tags=["notifications"], request=None, responses=ser.NotificationSerializer)
    def post(self, request, pk):
        note = get_object_or_404(Notification, pk=pk, recipient=request.user)
        mark_read(request.user, note.pk)
        note.refresh_from_db()
        return Response(ser.NotificationSerializer(note).data)


# ====================================================================== dashboard
class DashboardSummary(APIView):
    @extend_schema(tags=["dashboard"], responses=OpenApiTypes.OBJECT)
    def get(self, request):
        from apps.dashboards import services as dash

        roles = request.user.approved_role_codes()
        out = {"roles": sorted(roles),
               "unread_notifications": Notification.objects.filter(recipient=request.user, is_read=False).count()}
        if "LANDLORD" in roles:
            out["landlord"] = {k: v for k, v in dash.landlord_summary(request.user).items() if k != "expiring"}
        if "TENANT" in roles:
            t = dash.tenant_summary(request.user)
            out["tenant"] = {"current_agreement": t["current"].reference if t["current"] else None,
                             "pending_actions": t["pending_actions"], "history_count": t["history_count"],
                             "outstanding": t["outstanding"]}
        if "PROPERTY_DEALER" in roles:
            out["dealer"] = {k: v for k, v in dash.dealer_summary(request.user).items() if k != "recent"}
        if "LEGAL_OFFICER" in roles:
            out["legal"] = dash.legal_summary(request.user)
        if "POLICE_OFFICER" in roles:
            out["police"] = {k: v for k, v in dash.police_summary(request.user).items() if k != "recent"}
        return Response(out)


class DashboardStatistics(APIView):
    permission_classes = [IsAuthenticated, HasRole.of("DISTRICT_ADMIN", "PROVINCIAL_ADMIN", "SYSTEM_ADMIN")]

    @extend_schema(tags=["dashboard"], responses=OpenApiTypes.OBJECT)
    def get(self, request):
        from apps.dashboards import services as dash

        return Response(dash.admin_summary(request.user, system=request.user.has_role("SYSTEM_ADMIN")))
