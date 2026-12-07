import uuid

from django.conf import settings
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models
from django.db.models import F, Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.models import TimeStampedModel, UUIDModel
from apps.core.validators import mask_email, mask_mobile

from .roles import PRIVILEGED_ROLES, RoleCode


class UserManager(BaseUserManager):
    use_in_migrations = True

    def _create_user(self, email, password, **extra):
        if not email:
            raise ValueError("Email is required")
        email = self.normalize_email(email).lower()
        user = self.model(email=email, **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email, password=None, **extra):
        extra.setdefault("is_staff", False)
        extra.setdefault("is_superuser", False)
        return self._create_user(email, password, **extra)

    def create_superuser(self, email, password=None, **extra):
        extra.update(is_staff=True, is_superuser=True)
        return self._create_user(email, password, **extra)


class User(AbstractBaseUser, PermissionsMixin):
    """Custom user: email login, UUID id, verified contact channels, lockout and suspension state."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(unique=True)
    full_name = models.CharField(max_length=150)
    mobile_number = models.CharField(max_length=16, blank=True, help_text="E.164, e.g. +923001234567")
    email_verified_at = models.DateTimeField(null=True, blank=True)
    mobile_verified_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    is_suspended = models.BooleanField(default=False)
    suspended_reason = models.CharField(max_length=255, blank=True)
    mfa_required = models.BooleanField(default=False, help_text="Forced on for privileged roles")
    failed_login_count = models.PositiveSmallIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)
    is_demo_account = models.BooleanField(default=False, help_text="Fictional demonstration account")
    preferred_language = models.CharField(max_length=5, choices=settings.LANGUAGES, default="en")
    terms_accepted_at = models.DateTimeField(null=True, blank=True)
    date_joined = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["full_name"]
    objects = UserManager()

    class Meta:
        ordering = ["email"]
        indexes = [models.Index(fields=["mobile_number"])]

    def __str__(self):
        return self.full_name or self.email

    @property
    def masked_email(self):
        return mask_email(self.email)

    @property
    def masked_mobile(self):
        return mask_mobile(self.mobile_number)

    @property
    def contact_verified(self):
        return bool(self.email_verified_at and self.mobile_verified_at)

    def approved_role_codes(self):
        if not hasattr(self, "_role_cache"):
            self._role_cache = set(
                self.user_roles.filter(status=UserRole.Status.APPROVED).values_list("role__code", flat=True)
            )
        return self._role_cache

    def has_role(self, code):
        return code in self.approved_role_codes()

    @property
    def is_privileged(self):
        return bool(self.approved_role_codes() & PRIVILEGED_ROLES)

    def is_locked(self):
        return bool(self.locked_until and self.locked_until > timezone.now())


class Role(models.Model):
    code = models.CharField(max_length=32, choices=RoleCode.choices, unique=True)
    name = models.CharField(max_length=80)
    description = models.CharField(max_length=255, blank=True)
    is_privileged = models.BooleanField(default=False)
    requires_approval = models.BooleanField(default=True)
    permissions = models.ManyToManyField("auth.Permission", blank=True,
                                         help_text="Optional extra Django permissions granted with this role")

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return self.name


class UserRole(TimeStampedModel):
    class Status(models.TextChoices):
        PENDING = "PENDING", _("Pending approval")
        APPROVED = "APPROVED", _("Approved")
        REJECTED = "REJECTED", _("Rejected")
        REVOKED = "REVOKED", _("Revoked")

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="user_roles")
    role = models.ForeignKey(Role, on_delete=models.PROTECT, related_name="assignments")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    requested_at = models.DateTimeField(default=timezone.now)
    decided_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.CharField(max_length=255, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "role"], name="uniq_user_role"),
            models.CheckConstraint(condition=~Q(decided_by=F("user")), name="role_not_self_decided"),
        ]
        indexes = [models.Index(fields=["status", "role"])]

    def __str__(self):
        return f"{self.user} - {self.role.code} ({self.status})"


class UserProfile(TimeStampedModel):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="profile")
    father_or_husband_name = models.CharField(max_length=150, blank=True)
    gender = models.CharField(max_length=10, blank=True, choices=[("male", _("Male")), ("female", _("Female")),
                                                                     ("other", _("Other"))])
    address = models.CharField(max_length=255, blank=True)
    city = models.CharField(max_length=80, blank=True)
    district = models.ForeignKey("jurisdictions.District", null=True, blank=True, on_delete=models.SET_NULL)
    show_contact_to_counterparties = models.BooleanField(default=True)
    receive_sms = models.BooleanField(default=True)
    receive_email = models.BooleanField(default=True)

    def completeness(self):
        fields = [self.user.full_name, self.user.mobile_number, self.father_or_husband_name, self.address, self.city]
        return int(100 * sum(1 for f in fields if f) / len(fields))


class ProfessionalProfile(UUIDModel):
    class Kind(models.TextChoices):
        PROPERTY_DEALER = "PROPERTY_DEALER", _("Property dealer")
        LEGAL_OFFICER = "LEGAL_OFFICER", _("Notary / legal officer")
        POLICE_OFFICER = "POLICE_OFFICER", _("Police officer")

    class Status(models.TextChoices):
        PENDING = "PENDING", _("Pending")
        APPROVED = "APPROVED", _("Approved")
        REJECTED = "REJECTED", _("Rejected")

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="professional_profiles")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    organization = models.CharField(max_length=150, blank=True)
    license_or_service_number = models.CharField(max_length=60, blank=True)
    office_address = models.CharField(max_length=255, blank=True)
    district = models.ForeignKey("jurisdictions.District", null=True, blank=True, on_delete=models.SET_NULL)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    reviewed_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_note = models.CharField(max_length=255, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "kind"], name="uniq_professional_kind")]


class OTPChallenge(UUIDModel):
    """One-time code. Only an HMAC of the code is stored; codes expire, are single use and attempt-limited.

    `context_hash` binds a challenge to what it authorises (e.g. the exact agreement version hash for consent),
    so a code cannot be replayed for a different purpose or object.
    """

    class Purpose(models.TextChoices):
        MOBILE_VERIFY = "MOBILE_VERIFY", _("Mobile verification")
        EMAIL_VERIFY = "EMAIL_VERIFY", _("Email verification")
        LOGIN_MFA = "LOGIN_MFA", _("Login second factor")
        CONSENT = "CONSENT", _("Agreement consent")

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="otp_challenges")
    purpose = models.CharField(max_length=16, choices=Purpose.choices)
    channel = models.CharField(max_length=8, default="sms")
    code_hash = models.CharField(max_length=64)
    context_hash = models.CharField(max_length=64, blank=True)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    max_attempts = models.PositiveSmallIntegerField(default=5)
    consumed_at = models.DateTimeField(null=True, blank=True)
    invalidated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["user", "purpose", "created_at"])]

    @property
    def is_usable(self):
        return (not self.consumed_at and not self.invalidated_at and self.attempts < self.max_attempts
                and self.expires_at > timezone.now())


class UserSessionRecord(TimeStampedModel):
    """Device/session management: lets users see and revoke their active web sessions."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="session_records")
    session_key_hash = models.CharField(max_length=64, unique=True)
    user_agent = models.CharField(max_length=200, blank=True)
    ip_prefix = models.CharField(max_length=45, blank=True)
    last_seen_at = models.DateTimeField(default=timezone.now)
    revoked_at = models.DateTimeField(null=True, blank=True)
    mfa_passed = models.BooleanField(default=False)

    class Meta:
        ordering = ["-last_seen_at"]
