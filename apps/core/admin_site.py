"""Hardening for django.contrib.admin.

The stock admin has its own password-only login form, which would bypass MFA. We replace it with a
redirect to the platform login and require: active superuser, approved SYSTEM_ADMIN role and an
MFA-completed session."""
from django.contrib import admin
from django.shortcuts import redirect
from django.urls import reverse


def _has_permission(request):
    user = request.user
    return bool(user.is_active and user.is_authenticated and user.is_superuser and not user.is_suspended
                and user.has_role("SYSTEM_ADMIN") and request.session.get("mfa_verified_at"))


def _login(request, extra_context=None):
    return redirect(f"{reverse('accounts:login')}?next={request.get_full_path()}")


def harden():
    admin.site.has_permission = _has_permission
    admin.site.login = _login
