"""Email delivery wrapper (Django email backend). Bodies must never contain identity numbers."""
import logging

from django.conf import settings
from django.core.mail import send_mail

logger = logging.getLogger("pakrent.email")


def send_plain_email(to_email: str, subject: str, body: str) -> bool:
    try:
        send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [to_email], fail_silently=False)
        return True
    except Exception:  # network/provider failures must not break the business transaction
        logger.exception("Email delivery failed")
        return False
