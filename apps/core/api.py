"""API conventions shared by every app: pagination, error envelope and idempotency."""
import functools

from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.http import Http404
from rest_framework import exceptions, status
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import exception_handler

from .exceptions import DomainError


class StandardPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100


def standard_exception_handler(exc, context):
    """Return {"error": {"code", "message", "details"}} for every error; never leak internals."""
    if isinstance(exc, DomainError):
        from .exceptions import AuthorizationError

        http_status = 403 if isinstance(exc, AuthorizationError) else 400
        return Response({"error": {"code": exc.code, "message": exc.message, "details": {}}}, status=http_status)
    if isinstance(exc, DjangoValidationError):
        exc = exceptions.ValidationError(detail=exc.message_dict if hasattr(exc, "error_dict") else exc.messages)
    elif isinstance(exc, DjangoPermissionDenied):
        exc = exceptions.PermissionDenied()
    elif isinstance(exc, Http404):
        exc = exceptions.NotFound()
    response = exception_handler(exc, context)
    if response is None:
        return None
    code = getattr(exc, "default_code", "error")
    detail = response.data
    message = detail.get("detail") if isinstance(detail, dict) and "detail" in detail else "Request could not be processed."
    details = {} if isinstance(detail, dict) and set(detail) == {"detail"} else detail
    response.data = {"error": {"code": code, "message": str(message), "details": details}}
    return response


def idempotent(scope):
    """Decorator for APIView methods: replays the stored response when the same Idempotency-Key repeats."""

    def decorator(view_method):
        @functools.wraps(view_method)
        def wrapper(self, request, *args, **kwargs):
            from .models import IdempotencyRecord

            key = request.headers.get("Idempotency-Key", "").strip()[:80]
            if not key or not request.user.is_authenticated:
                return view_method(self, request, *args, **kwargs)
            full_scope = f"{scope}:{kwargs.get('pk', '')}"
            existing = IdempotencyRecord.objects.filter(user=request.user, key=key, scope=full_scope).first()
            if existing:
                resp = Response(existing.response_body, status=existing.status_code)
                resp["Idempotent-Replay"] = "true"
                return resp
            response = view_method(self, request, *args, **kwargs)
            if response.status_code < 500:
                try:
                    with transaction.atomic():
                        IdempotencyRecord.objects.create(
                            user=request.user, key=key, scope=full_scope,
                            status_code=response.status_code, response_body=response.data or {},
                        )
                except IntegrityError:
                    pass
            return response

        return wrapper

    return decorator


def error_response(message, code="invalid", http_status=status.HTTP_400_BAD_REQUEST, details=None):
    return Response({"error": {"code": code, "message": message, "details": details or {}}}, status=http_status)
