from django.conf import settings


def platform(request):
    ctx = {
        "PLATFORM_NAME": "PakRent Verify",
        "PLATFORM_TAGLINE": "One Platform. Every Rental Agreement. Secure, Transparent and Verifiable.",
        "DEMO_MODE": settings.DEMO_MODE,
        "POLICE_PROVIDER": settings.POLICE_VERIFICATION_PROVIDER,
    }
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        ctx["unread_notifications"] = user.notifications.filter(is_read=False).count()
        ctx["user_role_codes"] = sorted(user.approved_role_codes())
    return ctx
