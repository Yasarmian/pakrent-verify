from django.contrib.auth.signals import user_logged_in, user_logged_out
from django.dispatch import receiver
from django.utils import timezone

from apps.core.ratelimit import truncated_ip

from .models import UserSessionRecord


@receiver(user_logged_in)
def create_session_record(sender, request, user, **kwargs):
    from .services import session_hash

    if request is None or not hasattr(request, "session"):
        return
    if not request.session.session_key:
        request.session.save()
    UserSessionRecord.objects.update_or_create(
        session_key_hash=session_hash(request.session.session_key),
        defaults={"user": user, "user_agent": request.META.get("HTTP_USER_AGENT", "")[:200],
                  "ip_prefix": truncated_ip(request), "last_seen_at": timezone.now(), "mfa_passed": True},
    )
    request.session["last_activity"] = int(timezone.now().timestamp())


@receiver(user_logged_out)
def close_session_record(sender, request, user, **kwargs):
    from .services import session_hash

    if request is not None and getattr(request, "session", None) is not None and request.session.session_key:
        UserSessionRecord.objects.filter(session_key_hash=session_hash(request.session.session_key)).update(
            revoked_at=timezone.now())
