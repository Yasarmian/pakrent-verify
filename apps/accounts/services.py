"""Account business logic shared by web views and the REST API."""
import hashlib
import hmac
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import authenticate
from django.core import signing
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.audit import services as audit
from apps.audit.models import SecurityEvent
from apps.core import ratelimit
from apps.core.exceptions import AuthorizationError, DomainError
from apps.core.validators import normalize_pk_mobile
from apps.notifications.services import notify
from integrations.sms.providers import get_sms_provider
from integrations.email.sender import send_plain_email

from .models import OTPChallenge, ProfessionalProfile, Role, User, UserProfile, UserRole
from .roles import ADMIN_ROLES, AUTO_APPROVED, GRANTABLE_BY, PRIVILEGED_ROLES, PROFESSIONAL_ROLES, SELF_REGISTRABLE

EMAIL_VERIFY_SALT = "pakrent.email-verify"
MFA_TOKEN_SALT = "pakrent.mfa-pending"


class AuthError(DomainError):
    code = "authentication_failed"


# ---------------------------------------------------------------- registration
@transaction.atomic
def register_user(*, full_name, email, mobile_number, password, account_type, accepted_terms, request=None,
                  professional=None):
    if not accepted_terms:
        raise DomainError(_("You must accept the terms and privacy policy."))
    if account_type not in SELF_REGISTRABLE:
        audit.security_event(SecurityEvent.Kind.PRIVILEGE_ESCALATION, request=request, severity="HIGH",
                             details={"attempted_role": account_type})
        raise AuthorizationError(_("This account type cannot be selected during registration."))
    email = email.strip().lower()
    if User.objects.filter(email=email).exists():
        raise DomainError(_("An account with this email already exists."))
    user = User.objects.create_user(email=email, password=password, full_name=full_name.strip(),
                                    mobile_number=normalize_pk_mobile(mobile_number),
                                    terms_accepted_at=timezone.now())
    UserProfile.objects.create(user=user)
    request_role(user, account_type, professional=professional, request=request)
    audit.record("account.registered", actor=user, target=user, request=request,
                 metadata={"account_type": account_type})
    notify(user, "account_registered", {}, link="/accounts/verify/")
    transaction.on_commit(lambda: send_email_verification(user))
    return user


def request_role(user, role_code, *, professional=None, request=None):
    """A user asks for an additional role. Professional roles wait for approval; admin roles are refused."""
    if role_code not in SELF_REGISTRABLE:
        raise AuthorizationError(_("This role can only be granted by an authorised administrator."))
    role = Role.objects.get(code=role_code)
    approved = role_code in AUTO_APPROVED
    user_role, created = UserRole.objects.get_or_create(
        user=user, role=role,
        defaults={"status": UserRole.Status.APPROVED if approved else UserRole.Status.PENDING,
                  "decided_at": timezone.now() if approved else None,
                  "decision_note": "Self-service role" if approved else ""},
    )
    if not created and user_role.status in (UserRole.Status.REJECTED, UserRole.Status.REVOKED):
        raise DomainError(_("This role request was previously declined. Contact support."))
    if role_code in PROFESSIONAL_ROLES:
        data = professional or {}
        ProfessionalProfile.objects.update_or_create(
            user=user, kind=role_code,
            defaults={"organization": data.get("organization", "")[:150],
                      "license_or_service_number": data.get("license_or_service_number", "")[:60],
                      "office_address": data.get("office_address", "")[:255],
                      "district": data.get("district")},
        )
    user.__dict__.pop("_role_cache", None)
    if hasattr(user, "_role_cache"):
        del user._role_cache
    audit.record("role.requested", actor=user, target=user_role, request=request, metadata={"role": role_code})
    return user_role


def _actor_can_grant(actor, role_code):
    return bool(actor.approved_role_codes() & GRANTABLE_BY.get(role_code, set()))


@transaction.atomic
def grant_role(actor, user, role_code, *, note="", request=None):
    """Directly grant (and approve) a role. Enforces GRANTABLE_BY and forbids self-assignment."""
    if actor.pk == user.pk or not _actor_can_grant(actor, role_code):
        audit.security_event(SecurityEvent.Kind.PRIVILEGE_ESCALATION, user=actor, request=request, severity="HIGH",
                             details={"role": role_code, "target": str(user.pk), "self": actor.pk == user.pk})
        audit.record("role.grant", actor=actor, target=user, outcome="DENIED", request=request,
                     metadata={"role": role_code})
        raise AuthorizationError(_("You are not allowed to grant this role."))
    role = Role.objects.get(code=role_code)
    user_role, _created = UserRole.objects.update_or_create(
        user=user, role=role,
        defaults={"status": UserRole.Status.APPROVED, "decided_by": actor, "decided_at": timezone.now(),
                  "decision_note": note[:255]},
    )
    if role_code in PRIVILEGED_ROLES and not user.mfa_required:
        User.objects.filter(pk=user.pk).update(mfa_required=True)
    audit.record("role.granted", actor=actor, target=user, request=request, metadata={"role": role_code})
    notify(user, "role_decision", {"role": role.name, "outcome": "approved"})
    return user_role


@transaction.atomic
def decide_role_request(actor, user_role, approve, *, note="", request=None):
    user_role = UserRole.objects.select_for_update().select_related("role", "user").get(pk=user_role.pk)
    code = user_role.role.code
    if actor.pk == user_role.user_id or not _actor_can_grant(actor, code):
        audit.security_event(SecurityEvent.Kind.PRIVILEGE_ESCALATION, user=actor, request=request, severity="HIGH",
                             details={"role": code, "target": str(user_role.user_id)})
        raise AuthorizationError(_("You are not allowed to decide this role request."))
    if user_role.status != UserRole.Status.PENDING:
        raise DomainError(_("This request has already been decided."))
    user_role.status = UserRole.Status.APPROVED if approve else UserRole.Status.REJECTED
    user_role.decided_by, user_role.decided_at, user_role.decision_note = actor, timezone.now(), note[:255]
    user_role.save()
    ProfessionalProfile.objects.filter(user=user_role.user, kind=code).update(
        status="APPROVED" if approve else "REJECTED", reviewed_by=actor, reviewed_at=timezone.now(),
        review_note=note[:255])
    if approve and code in PRIVILEGED_ROLES:
        User.objects.filter(pk=user_role.user_id).update(mfa_required=True)
    audit.record("role.approved" if approve else "role.rejected", actor=actor, target=user_role.user,
                 request=request, metadata={"role": code})
    notify(user_role.user, "role_decision", {"role": user_role.role.name,
                                             "outcome": "approved" if approve else "declined"})
    return user_role


@transaction.atomic
def revoke_role(actor, user_role, *, note="", request=None):
    code = user_role.role.code
    if actor.pk == user_role.user_id or not _actor_can_grant(actor, code):
        raise AuthorizationError(_("You are not allowed to revoke this role."))
    user_role.status, user_role.decided_by, user_role.decided_at = UserRole.Status.REVOKED, actor, timezone.now()
    user_role.decision_note = note[:255]
    user_role.save()
    audit.record("role.revoked", actor=actor, target=user_role.user, request=request, metadata={"role": code})


def set_suspension(actor, user, suspended, *, reason="", request=None):
    if not actor.has_role("SYSTEM_ADMIN") or actor.pk == user.pk:
        raise AuthorizationError(_("Not allowed."))
    if suspended and user.approved_role_codes() & ADMIN_ROLES and not actor.is_superuser:
        raise AuthorizationError(_("Administrator accounts can only be suspended by a break-glass superuser."))
    User.objects.filter(pk=user.pk).update(is_suspended=suspended, suspended_reason=reason[:255] if suspended else "")
    if suspended:
        revoke_all_sessions(user)
        audit.security_event(SecurityEvent.Kind.ACCOUNT_SUSPENDED, user=user, request=request, severity="WARNING")
    audit.record("account.suspended" if suspended else "account.reactivated", actor=actor, target=user,
                 request=request)


# ---------------------------------------------------------------- email verification
def make_email_token(user):
    return signing.dumps({"u": str(user.pk), "e": user.email}, salt=EMAIL_VERIFY_SALT, compress=True)


def send_email_verification(user):
    token = make_email_token(user)
    link = f"{settings.SITE_URL}/accounts/verify-email/{token}/"
    send_plain_email(user.email, "PakRent Verify: verify your email address",
                     f"Open this link within 48 hours to verify your email address:\n{link}\n\n"
                     "If you did not create an account, ignore this message.")
    return token


def confirm_email_token(token, request=None):
    try:
        data = signing.loads(token, salt=EMAIL_VERIFY_SALT, max_age=60 * 60 * 48)
    except signing.BadSignature as exc:
        raise DomainError(_("This verification link is invalid or has expired.")) from exc
    user = User.objects.filter(pk=data["u"], email=data["e"]).first()
    if not user:
        raise DomainError(_("This verification link is invalid or has expired."))
    if not user.email_verified_at:
        user.email_verified_at = timezone.now()
        user.save(update_fields=["email_verified_at"])
        audit.record("contact.email_verified", actor=user, target=user, request=request)
        notify(user, "contact_verified", {"channel": "email"}, dedupe_key="email-verified")
    return user


# ---------------------------------------------------------------- OTP
def _otp_hash(challenge_id, code):
    return hmac.new(settings.HASH_PEPPER.encode(), f"otp:{challenge_id}:{code}".encode(), hashlib.sha256).hexdigest()


def issue_otp(user, purpose, *, context_hash="", channel="sms"):
    """Create a new challenge (invalidating older open ones) and deliver it. Returns (challenge, code).

    The plaintext code is returned to the caller only so it can be delivered; it is never persisted.
    """
    recent = OTPChallenge.objects.filter(user=user, purpose=purpose, consumed_at__isnull=True,
                                         created_at__gte=timezone.now() - timedelta(
                                             seconds=settings.OTP_RESEND_COOLDOWN_SECONDS)).exists()
    # Fictional demo accounts receive no real SMS, so the resend cooldown only gets in the way of demonstrations
    # (e.g. signing in again within a minute). The hourly rate limit below still applies to them.
    demo_account = settings.DEMO_MODE and getattr(user, "is_demo_account", False)
    if recent and not demo_account and not getattr(settings, "OTP_DISABLE_COOLDOWN", False):
        raise DomainError(_("Please wait a minute before requesting another code."), code="otp_cooldown")
    if not ratelimit.hit("otp-issue", str(user.pk), 10, 3600):
        raise DomainError(_("Too many codes requested. Try again later."), code="rate_limited")
    with transaction.atomic():
        OTPChallenge.objects.filter(user=user, purpose=purpose, consumed_at__isnull=True,
                                    invalidated_at__isnull=True).update(invalidated_at=timezone.now())
        code = f"{secrets.randbelow(1_000_000):06d}"
        challenge = OTPChallenge(user=user, purpose=purpose, channel=channel, context_hash=context_hash,
                                 expires_at=timezone.now() + timedelta(seconds=settings.OTP_TTL_SECONDS),
                                 max_attempts=settings.OTP_MAX_ATTEMPTS, code_hash="pending")
        challenge.save()
        challenge.code_hash = _otp_hash(challenge.pk, code)
        challenge.save(update_fields=["code_hash"])
    text = f"PakRent Verify code: {code}. Valid for {settings.OTP_TTL_SECONDS // 60} minutes. Do not share it."
    if channel == "email":
        send_plain_email(user.email, "PakRent Verify one-time code", text)
    elif user.mobile_number:
        get_sms_provider().send(user.mobile_number, text)
    return challenge, code


def verify_otp(user, purpose, code, *, context_hash="", request=None):
    """Validate a code. Single use, expiring, attempt-limited and bound to its context.

    Failures are raised only after the transaction has committed, so the attempt counter and invalidation are
    persisted (raising inside the atomic block would roll them back and silently disable brute-force limits)."""
    code = (code or "").strip()
    error = None
    with transaction.atomic():
        challenge = (OTPChallenge.objects.select_for_update()
                     .filter(user=user, purpose=purpose, consumed_at__isnull=True, invalidated_at__isnull=True)
                     .order_by("-created_at").first())
        if challenge is None:
            error = DomainError(_("No active code. Request a new one."), code="otp_invalid")
        elif challenge.expires_at <= timezone.now():
            challenge.invalidated_at = timezone.now()
            challenge.save(update_fields=["invalidated_at"])
            error = DomainError(_("This code has expired. Request a new one."), code="otp_expired")
        elif challenge.attempts >= challenge.max_attempts:
            error = DomainError(_("Too many attempts. Request a new code."), code="otp_locked")
        elif context_hash and not hmac.compare_digest(challenge.context_hash, context_hash):
            error = DomainError(_("This code was issued for a different request."), code="otp_context")
        else:
            challenge.attempts += 1
            if hmac.compare_digest(challenge.code_hash, _otp_hash(challenge.pk, code)):
                challenge.consumed_at = timezone.now()
                challenge.save(update_fields=["attempts", "consumed_at"])
            else:
                exhausted = challenge.attempts >= challenge.max_attempts
                if exhausted:
                    challenge.invalidated_at = timezone.now()
                challenge.save(update_fields=["attempts", "invalidated_at"])
                if exhausted:
                    audit.security_event(SecurityEvent.Kind.OTP_EXHAUSTED, user=user, request=request,
                                         severity="WARNING", details={"purpose": purpose})
                error = DomainError(_("Incorrect code."), code="otp_incorrect")
    if error is not None:
        raise error
    return challenge


def confirm_mobile(user, code, request=None):
    verify_otp(user, OTPChallenge.Purpose.MOBILE_VERIFY, code, request=request)
    user.mobile_verified_at = timezone.now()
    user.save(update_fields=["mobile_verified_at"])
    audit.record("contact.mobile_verified", actor=user, target=user, request=request)
    notify(user, "contact_verified", {"channel": "mobile number"}, dedupe_key="mobile-verified")
    return user


# ---------------------------------------------------------------- login
def check_credentials(request, email, password):
    """Password step of login with IP+account rate limiting and progressive lockout.

    Returns the user (not yet logged in). Raises AuthError with a generic message on any failure.
    """
    email = (email or "").strip().lower()
    ip = ratelimit.client_ip(request)
    generic = _("Invalid email or password, or the account is locked.")
    if not ratelimit.hit("login-ip", ip, 30, 600) or not ratelimit.hit("login-acct", email, 10, 600):
        audit.security_event(SecurityEvent.Kind.RATE_LIMITED, request=request, severity="WARNING",
                             details={"bucket": "login"})
        raise AuthError(_("Too many login attempts. Please wait and try again."), code="rate_limited")
    user = authenticate(request, email=email, password=password)
    if user is None:
        target = User.objects.filter(email=email).first()
        if target:
            target.failed_login_count += 1
            fields = ["failed_login_count"]
            if target.failed_login_count >= settings.LOGIN_MAX_FAILURES:
                target.locked_until = timezone.now() + timedelta(minutes=settings.LOGIN_LOCKOUT_MINUTES)
                target.failed_login_count = 0
                fields.append("locked_until")
                audit.security_event(SecurityEvent.Kind.ACCOUNT_LOCKED, user=target, request=request,
                                     severity="HIGH")
                notify(target, "security_alert", {"event": "Your account was temporarily locked after failed "
                                                           "sign-in attempts"}, level="security")
            target.save(update_fields=fields)
        audit.security_event(SecurityEvent.Kind.LOGIN_FAILED, user=target, request=request, severity="INFO")
        audit.record("auth.login", actor=None, target_type="accounts.user", target_id=str(target.pk) if target else "",
                     outcome="FAILURE", request=request)
        raise AuthError(generic)
    if user.failed_login_count:
        User.objects.filter(pk=user.pk).update(failed_login_count=0)
    return user


def needs_mfa(user):
    return user.mfa_required or user.is_privileged


def make_mfa_token(user):
    return signing.dumps({"u": str(user.pk)}, salt=MFA_TOKEN_SALT)


def read_mfa_token(token):
    try:
        data = signing.loads(token, salt=MFA_TOKEN_SALT, max_age=settings.OTP_TTL_SECONDS)
    except signing.BadSignature as exc:
        raise AuthError(_("Sign-in session expired. Start again.")) from exc
    return User.objects.get(pk=data["u"])


def record_successful_login(user, request, *, method="password"):
    User.objects.filter(pk=user.pk).update(last_login=timezone.now(), failed_login_count=0)
    audit.record("auth.login", actor=user, target=user, request=request, metadata={"method": method})
    audit.security_event(SecurityEvent.Kind.NEW_LOGIN, user=user, request=request)


# ---------------------------------------------------------------- sessions
def session_hash(session_key):
    return hashlib.sha256((session_key or "").encode()).hexdigest()


def revoke_all_sessions(user, except_key=None):
    from django.contrib.sessions.models import Session

    from .models import UserSessionRecord

    records = UserSessionRecord.objects.filter(user=user, revoked_at__isnull=True)
    if except_key:
        records = records.exclude(session_key_hash=session_hash(except_key))
    records.update(revoked_at=timezone.now())
    # Remove the server-side sessions themselves.
    for s in Session.objects.filter(expire_date__gt=timezone.now()).iterator():
        if except_key and s.session_key == except_key:
            continue
        if s.get_decoded().get("_auth_user_id") == str(user.pk):
            s.delete()
    # Revoke outstanding JWT refresh tokens as well.
    try:
        from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

        for tok in OutstandingToken.objects.filter(user=user):
            BlacklistedToken.objects.get_or_create(token=tok)
    except Exception:  # pragma: no cover
        pass
