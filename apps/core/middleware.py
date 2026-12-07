import re
import uuid

from django.conf import settings

from .logging import set_correlation_id

_SAFE_ID = re.compile(r"^[A-Za-z0-9\-]{8,64}$")


class CorrelationIdMiddleware:
    """Attach a correlation id to each request (accepts a well-formed X-Request-ID from the proxy)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        incoming = request.headers.get("X-Request-ID", "")
        request.correlation_id = incoming if _SAFE_ID.match(incoming) else uuid.uuid4().hex
        set_correlation_id(request.correlation_id)
        response = self.get_response(request)
        response["X-Request-ID"] = request.correlation_id
        set_correlation_id("-")
        return response


class SecurityHeadersMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.path.startswith("/api/docs/"):
            # Swagger UI is served by drf-spectacular from self-hosted assets is not bundled; allow its CDN only here.
            response.setdefault(
                "Content-Security-Policy",
                "default-src 'self'; script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
                "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; img-src 'self' data: https://cdn.jsdelivr.net; "
                "frame-ancestors 'none'",
            )
        else:
            response.setdefault("Content-Security-Policy", settings.CONTENT_SECURITY_POLICY)
        response.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()")
        response.setdefault("Cross-Origin-Resource-Policy", "same-origin")
        if getattr(request, "user", None) is not None and request.user.is_authenticated:
            response.setdefault("Cache-Control", "no-store")
        return response
