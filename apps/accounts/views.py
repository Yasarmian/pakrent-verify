from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout, update_session_auth_hash, views as auth_views
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_POST

from apps.audit import services as audit
from apps.audit.models import SecurityEvent
from apps.core.exceptions import DomainError
from apps.documents.models import DocumentCategory
from apps.documents.services import store_document
from apps.identities.services import save_identity, submit_identity_verification
from apps.notifications.services import notify

from . import services
from .forms import DocumentUploadForm, IdentityForm, LoginForm, MobileChangeForm, OTPForm, ProfileForm, RegistrationForm
from .models import OTPChallenge, User, UserProfile, UserSessionRecord
from .roles import SELF_REGISTRABLE, RoleCode

BACKEND = "apps.accounts.backends.EmailBackend"


def demo_code_visible(user):
    """Demonstration affordance: show OTPs on screen only for fictional demo accounts in DEMO_MODE."""
    return settings.DEMO_MODE and user.is_demo_account


def _safe_next(request, default="dashboards:home"):
    nxt = request.POST.get("next") or request.GET.get("next")
    if nxt and url_has_allowed_host_and_scheme(nxt, {request.get_host()}, require_https=request.is_secure()):
        return nxt
    return reverse_lazy(default)


@sensitive_post_parameters("password1", "password2")
def register(request):
    if request.user.is_authenticated:
        return redirect("dashboards:home")
    initial = {"account_type": request.GET.get("type")} if request.GET.get("type") in SELF_REGISTRABLE else {}
    form = RegistrationForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            user = services.register_user(
                full_name=d["full_name"], email=d["email"], mobile_number=d["mobile_number"], password=d["password1"],
                account_type=d["account_type"], accepted_terms=d["accept_terms"], request=request,
                professional={"organization": d.get("organization", ""), "district": d.get("district"),
                              "license_or_service_number": d.get("license_or_service_number", "")})
        except DomainError as exc:
            messages.error(request, exc.message)
        else:
            login(request, user, backend=BACKEND)
            services.record_successful_login(user, request, method="registration")
            messages.success(request, _("Account created. Verify your email and mobile number to continue."))
            if d["account_type"] not in (RoleCode.LANDLORD, RoleCode.TENANT):
                messages.info(request, _("Your professional account request is pending approval."))
            return redirect("accounts:verify_contact")
    return render(request, "accounts/register.html", {"form": form})


@sensitive_post_parameters("password")
def login_view(request):
    if request.user.is_authenticated:
        return redirect("dashboards:home")
    form = LoginForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            user = services.check_credentials(request, form.cleaned_data["email"], form.cleaned_data["password"])
        except DomainError as exc:
            messages.error(request, exc.message)
        else:
            if services.needs_mfa(user):
                request.session.cycle_key()
                request.session["mfa_user"] = str(user.pk)
                request.session["mfa_started"] = int(timezone.now().timestamp())
                request.session["mfa_next"] = str(_safe_next(request))
                return _send_mfa(request, user)
            login(request, user, backend=BACKEND)
            services.record_successful_login(user, request)
            return redirect(_safe_next(request))
    return render(request, "accounts/login.html", {"form": form, "next": request.GET.get("next", "")})


def _pending_mfa_user(request):
    uid = request.session.get("mfa_user")
    started = request.session.get("mfa_started", 0)
    if not uid or timezone.now().timestamp() - started > settings.OTP_TTL_SECONDS * 2:
        return None
    return User.objects.filter(pk=uid).first()


def _send_mfa(request, user):
    ctx = {"form": OTPForm(), "masked": user.masked_mobile or user.masked_email}
    try:
        _challenge, code = services.issue_otp(user, OTPChallenge.Purpose.LOGIN_MFA,
                                              channel="sms" if user.mobile_number else "email")
        if demo_code_visible(user):
            ctx["demo_code"] = code
    except DomainError as exc:
        messages.warning(request, exc.message)
    return render(request, "accounts/mfa.html", ctx)


def mfa_view(request):
    user = _pending_mfa_user(request)
    if user is None:
        messages.error(request, _("Your sign-in session expired. Please sign in again."))
        return redirect("accounts:login")
    if request.method == "POST" and "resend" in request.POST:
        return _send_mfa(request, user)
    form = OTPForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            services.verify_otp(user, OTPChallenge.Purpose.LOGIN_MFA, form.cleaned_data["code"], request=request)
        except DomainError as exc:
            audit.security_event(SecurityEvent.Kind.MFA_FAILED, user=user, request=request, severity="WARNING")
            messages.error(request, exc.message)
        else:
            nxt = request.session.get("mfa_next") or reverse_lazy("dashboards:home")
            login(request, user, backend=BACKEND)
            request.session["mfa_verified_at"] = int(timezone.now().timestamp())
            services.record_successful_login(user, request, method="password+otp")
            return redirect(nxt)
    return render(request, "accounts/mfa.html", {"form": form, "masked": user.masked_mobile or user.masked_email})


@require_POST
def logout_view(request):
    if request.user.is_authenticated:
        audit.record("auth.logout", actor=request.user, target=request.user, request=request)
    logout(request)
    messages.info(request, _("You have signed out."))
    return redirect("core:home")


@login_required
def verify_contact(request):
    user = request.user
    ctx = {"otp_form": OTPForm()}
    if request.method == "POST":
        action = request.POST.get("action")
        try:
            if action == "resend_email":
                services.send_email_verification(user)
                messages.success(request, _("A new verification link was sent to your email."))
            elif action == "send_mobile_otp":
                _c, code = services.issue_otp(user, OTPChallenge.Purpose.MOBILE_VERIFY, channel="sms")
                ctx["otp_sent"] = True
                if demo_code_visible(user):
                    ctx["demo_code"] = code
                messages.info(request, _("A code was sent to %(m)s.") % {"m": user.masked_mobile})
            elif action == "confirm_mobile":
                form = OTPForm(request.POST)
                if form.is_valid():
                    services.confirm_mobile(user, form.cleaned_data["code"], request=request)
                    messages.success(request, _("Mobile number verified."))
                    return redirect("accounts:verify_contact")
                ctx["otp_form"], ctx["otp_sent"] = form, True
        except DomainError as exc:
            messages.error(request, exc.message)
            ctx["otp_sent"] = action == "confirm_mobile"
    return render(request, "accounts/verify_contact.html", ctx)


def verify_email(request, token):
    try:
        services.confirm_email_token(token, request=request)
        messages.success(request, _("Your email address is verified."))
    except DomainError as exc:
        messages.error(request, exc.message)
    return redirect("accounts:verify_contact" if request.user.is_authenticated else "accounts:login")


@login_required
def profile(request):
    prof, _created = UserProfile.objects.get_or_create(user=request.user)
    form = ProfileForm(request.POST or None, instance=prof,
                       initial={"full_name": request.user.full_name,
                                "preferred_language": request.user.preferred_language})
    mobile_form = MobileChangeForm()
    if request.method == "POST" and request.POST.get("action") == "mobile":
        mobile_form = MobileChangeForm(request.POST)
        if mobile_form.is_valid():
            User.objects.filter(pk=request.user.pk).update(mobile_number=mobile_form.cleaned_data["mobile_number"],
                                                           mobile_verified_at=None)
            audit.record("account.mobile_changed", actor=request.user, target=request.user, request=request)
            notify(request.user, "security_alert", {"event": "Your mobile number was changed"}, level="security")
            messages.info(request, _("Mobile number updated. Please verify it."))
            return redirect("accounts:verify_contact")
    elif request.method == "POST" and form.is_valid():
        form.save()
        User.objects.filter(pk=request.user.pk).update(full_name=form.cleaned_data["full_name"].strip(),
                                                       preferred_language=form.cleaned_data["preferred_language"])
        audit.record("account.profile_updated", actor=request.user, target=request.user, request=request)
        messages.success(request, _("Profile saved."))
        return redirect("accounts:profile")
    roles = request.user.user_roles.select_related("role")
    requestable = [c for c in SELF_REGISTRABLE if not roles.filter(role__code=c).exists()]
    return render(request, "accounts/profile.html", {"form": form, "mobile_form": mobile_form, "roles": roles,
                                                     "requestable": sorted(requestable)})


@login_required
@require_POST
def request_role(request):
    code = request.POST.get("role")
    try:
        services.request_role(request.user, code, request=request,
                              professional={"organization": request.POST.get("organization", ""),
                                            "license_or_service_number": request.POST.get("license", "")})
        messages.success(request, _("Role request recorded."))
    except (DomainError, Exception) as exc:  # Role.DoesNotExist for unknown codes
        messages.error(request, getattr(exc, "message", _("This role cannot be requested.")))
    return redirect("accounts:profile")


@login_required
def identity(request):
    record = getattr(request.user, "identity", None)
    form = IdentityForm(request.POST or None, initial={
        "document_type": record.document_type if record else "CNIC",
        "name_on_document": record.name_on_document if record else request.user.full_name})
    upload = DocumentUploadForm()
    if request.method == "POST":
        action = request.POST.get("action")
        try:
            if action == "save" and form.is_valid():
                save_identity(request.user, request=request, **form.cleaned_data)
                messages.success(request, _("Identity details saved. The number is stored encrypted."))
                return redirect("accounts:identity")
            if action == "upload":
                upload = DocumentUploadForm(request.POST, request.FILES)
                category = request.POST.get("category")
                if record is None:
                    raise DomainError(_("Save your identity details first."))
                if category not in (DocumentCategory.CNIC_FRONT, DocumentCategory.CNIC_BACK,
                                    DocumentCategory.ALT_IDENTITY):
                    raise DomainError(_("Choose a document type."))
                if upload.is_valid():
                    prev = record.documents.filter(category=category, is_current=True).first()
                    doc = store_document(upload.cleaned_data["file"], category=category, uploaded_by=request.user,
                                         identity=record, supersedes=prev, request=request)
                    if doc.scan_status == "QUARANTINED":
                        messages.error(request, _("The file failed security checks and was quarantined."))
                    else:
                        messages.success(request, _("Document uploaded."))
                    return redirect("accounts:identity")
            if action == "submit":
                req = submit_identity_verification(request.user, request=request)
                if req.is_simulated:
                    messages.warning(request, _("Simulated verification completed (demonstration only - not NADRA)."))
                else:
                    messages.success(request, _("Submitted for manual document review."))
                return redirect("accounts:identity")
        except DomainError as exc:
            messages.error(request, exc.message)
    docs = record.documents.filter(is_current=True) if record else []
    return render(request, "accounts/identity.html", {"record": record, "form": form, "upload": upload, "docs": docs,
                                                      "requests": record.requests.all()[:5] if record else []})


@login_required
def sessions(request):
    current = services.session_hash(request.session.session_key)
    if request.method == "POST":
        if request.POST.get("action") == "revoke_others":
            services.revoke_all_sessions(request.user, except_key=request.session.session_key)
            audit.security_event(SecurityEvent.Kind.SESSION_REVOKED, user=request.user, request=request)
            messages.success(request, _("All other sessions were signed out."))
        else:
            rec = get_object_or_404(UserSessionRecord, pk=request.POST.get("session"), user=request.user)
            rec.revoked_at = timezone.now()
            rec.save(update_fields=["revoked_at"])
            audit.security_event(SecurityEvent.Kind.SESSION_REVOKED, user=request.user, request=request)
            messages.success(request, _("Session signed out."))
        return redirect("accounts:sessions")
    records = UserSessionRecord.objects.filter(user=request.user, revoked_at__isnull=True)[:20]
    return render(request, "accounts/sessions.html", {"records": records, "current": current,
                                                      "events": request.user.security_events.all()[:10]})


class PasswordChangeView(auth_views.PasswordChangeView):
    template_name = "accounts/password_change.html"
    success_url = reverse_lazy("dashboards:home")

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        for f in form.fields.values():
            f.widget.attrs["class"] = "form-control"
        return form

    def form_valid(self, form):
        response = super().form_valid(form)
        update_session_auth_hash(self.request, form.user)
        services.revoke_all_sessions(form.user, except_key=self.request.session.session_key)
        audit.security_event(SecurityEvent.Kind.PASSWORD_CHANGED, user=form.user, request=self.request)
        audit.record("auth.password_changed", actor=form.user, target=form.user, request=self.request)
        notify(form.user, "security_alert", {"event": "Your password was changed"}, level="security")
        messages.success(self.request, _("Password changed. Other sessions were signed out."))
        return response


class StyledFormMixin:
    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        for f in form.fields.values():
            f.widget.attrs["class"] = "form-control"
        return form


class PasswordResetView(StyledFormMixin, auth_views.PasswordResetView):
    template_name = "accounts/password_reset.html"
    email_template_name = "accounts/password_reset_email.txt"
    subject_template_name = "accounts/password_reset_subject.txt"
    success_url = reverse_lazy("accounts:password_reset_done")

    def form_valid(self, form):
        from apps.core import ratelimit

        if not ratelimit.hit("pwreset", ratelimit.client_ip(self.request), 5, 3600):
            messages.error(self.request, _("Too many requests. Try again later."))
            return redirect("accounts:password_reset")
        audit.record("auth.password_reset_requested", request=self.request)
        return super().form_valid(form)


class PasswordResetConfirmView(StyledFormMixin, auth_views.PasswordResetConfirmView):
    template_name = "accounts/password_reset_confirm.html"
    success_url = reverse_lazy("accounts:password_reset_complete")

    def form_valid(self, form):
        response = super().form_valid(form)
        services.revoke_all_sessions(form.user)
        User.objects.filter(pk=form.user.pk).update(locked_until=None, failed_login_count=0)
        audit.record("auth.password_reset_completed", actor=None, target=form.user, request=self.request)
        notify(form.user, "security_alert", {"event": "Your password was reset"}, level="security")
        return response
