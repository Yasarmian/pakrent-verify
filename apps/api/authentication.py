from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework import exceptions
from rest_framework_simplejwt.authentication import JWTAuthentication


class StatefulJWTAuthentication(JWTAuthentication):
    """JWT authentication that also enforces account state (suspension, lockout, deactivation) on every request,
    so a suspended user's still-valid access token stops working immediately."""

    def get_user(self, validated_token):
        user = super().get_user(validated_token)
        if user.is_suspended or not user.is_active:
            raise exceptions.AuthenticationFailed(_("Account is not active."), code="account_inactive")
        if user.locked_until and user.locked_until > timezone.now():
            raise exceptions.AuthenticationFailed(_("Account is temporarily locked."), code="account_locked")
        return user
