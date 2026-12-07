"""Production settings: HTTPS only, DEBUG off, private S3-compatible storage required."""
from .base import *  # noqa: F401,F403
from .base import env, env_bool, STORAGE_BUCKET, STORAGES
from django.core.exceptions import ImproperlyConfigured

DEBUG = False
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = env_bool("SECURE_SSL_REDIRECT", True)
SECURE_REDIRECT_EXEMPT = [r"^health/$"]
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
LANGUAGE_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = int(env("SECURE_HSTS_SECONDS", "31536000"))
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = False
EMAIL_BACKEND = env("EMAIL_BACKEND", "django.core.mail.backends.smtp.EmailBackend")

if not STORAGE_BUCKET and not env_bool("ALLOW_LOCAL_PRIVATE_STORAGE", False):
    raise ImproperlyConfigured(
        "Production requires private object storage (STORAGE_BUCKET). Hosting filesystems are ephemeral."
    )

if STORAGE_BUCKET:
    _s3 = {
        "BACKEND": "storages.backends.s3.S3Storage",
        "OPTIONS": {
            "bucket_name": STORAGE_BUCKET,
            "endpoint_url": env("STORAGE_ENDPOINT", None) or None,
            "access_key": env("STORAGE_ACCESS_KEY", ""),
            "secret_key": env("STORAGE_SECRET_KEY", ""),
            "region_name": env("STORAGE_REGION", None) or None,
            "default_acl": "private",
            "querystring_auth": True,
            "querystring_expire": 300,
            "file_overwrite": False,
            "object_parameters": {"ServerSideEncryption": "AES256"} if env_bool("STORAGE_SSE", True) else {},
        },
    }
    STORAGES = {**STORAGES, "default": _s3, "private": _s3}

if not DEMO_MODE and SMS_PROVIDER == "console":  # noqa: F405
    raise ImproperlyConfigured(
        "SMS_PROVIDER=console writes one-time codes to the logs. Configure a real SMS gateway (or 'disabled' and "
        "e-mail OTP) when DEMO_MODE is off."
    )
