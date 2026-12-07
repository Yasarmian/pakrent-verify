import time

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import logout
from django.shortcuts import redirect
from django.utils import timezone

from .models import UserSessionRecord


class AccountStateMiddleware:
    """Enforces suspension, revoked sessions (device management) and idle timeout for web sessions."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated and hasattr(request, "session") and request.session.session_key:
            from .services import session_hash

            now = int(time.time())
            last = request.session.get("last_activity", now)
            key_hash = session_hash(request.session.session_key)
            record = UserSessionRecord.objects.filter(session_key_hash=key_hash).only("revoked_at", "last_seen_at").first()
            reason = None
            if user.is_suspended:
                reason = "Your account is suspended."
            elif record is not None and record.revoked_at:
                reason = "This session was signed out."
            elif now - last > settings.SESSION_IDLE_TIMEOUT:
                reason = "Your session expired due to inactivity."
            if reason:
                logout(request)
                if not request.path.startswith("/api/"):
                    messages.info(request, reason)
                    return redirect("accounts:login")
            else:
                request.session["last_activity"] = now
                if record is not None and (timezone.now() - record.last_seen_at).total_seconds() > 60:
                    UserSessionRecord.objects.filter(pk=record.pk).update(last_seen_at=timezone.now())
        return self.get_response(request)
