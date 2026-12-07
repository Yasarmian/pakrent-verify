"""Test settings. PostgreSQL is used (same as production). Keys below are throwaway test-only values."""
import os
import tempfile

os.environ.setdefault("DJANGO_SECRET_KEY", "test-only-secret-key-not-for-production-use-0123456789")
os.environ.setdefault("FIELD_ENCRYPTION_KEY", "q7xC1vO4rN0b8Hc7Gz2QeYp7Zc3mJ9a4Wl6uF2sT1dE=")
os.environ.setdefault("HASH_PEPPER", "test-only-pepper")
os.environ.setdefault("AUDIT_CHECKPOINT_KEY", "test-only-audit-key")
os.environ.setdefault("JWT_SIGNING_KEY", "test-only-jwt-signing-key-0123456789abcdef")
os.environ.setdefault("DEMO_MODE", "true")

from .base import *  # noqa: E402,F401,F403
from .base import STORAGES  # noqa: E402

DEBUG = False
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]  # speed only; never used outside tests
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
PRIVATE_MEDIA_ROOT = Path(tempfile.mkdtemp(prefix="pakrent-test-media-"))  # noqa: F405
STORAGES = {
    **STORAGES,
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage",
                "OPTIONS": {"location": str(PRIVATE_MEDIA_ROOT), "base_url": None}},
    "private": {"BACKEND": "django.core.files.storage.FileSystemStorage",
                "OPTIONS": {"location": str(PRIVATE_MEDIA_ROOT), "base_url": None}},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
REST_FRAMEWORK = {**REST_FRAMEWORK}  # noqa: F405
REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"] = {k: "1000/min" for k in REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]}
# Ordinary tests run inside one rolled-back transaction; writing security events through the second connection
# would escape it. tests/test_security_events.py switches this on explicitly with a transactional test.
SECURITY_EVENTS_SIDE_CONNECTION = False
