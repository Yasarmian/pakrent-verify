import functools

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied

from apps.audit import services as audit


def role_required(*codes):
    """Require an approved role. Denials are audited (broken-access-control monitoring)."""

    def decorator(view):
        @login_required
        @functools.wraps(view)
        def wrapper(request, *args, **kwargs):
            if not request.user.approved_role_codes() & set(codes):
                audit.record("access.denied", actor=request.user, outcome="DENIED", request=request,
                             metadata={"view": view.__name__})
                raise PermissionDenied
            return view(request, *args, **kwargs)

        return wrapper

    return decorator
