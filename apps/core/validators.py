"""Input validators and normalisers for Pakistani identifiers."""
import re

from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _

CNIC_RE = re.compile(r"^\d{5}-\d{7}-\d$")
DEMO_CNIC_PREFIX = "00000-"  # synthetic numbers; real CNICs never start with 0


def normalize_cnic(value: str) -> str:
    digits = re.sub(r"\D", "", value or "")
    if len(digits) != 13:
        raise ValidationError(_("CNIC must contain 13 digits in the format XXXXX-XXXXXXX-X."))
    return f"{digits[:5]}-{digits[5:12]}-{digits[12]}"


def validate_cnic(value: str):
    if not CNIC_RE.match(value or ""):
        raise ValidationError(_("Enter a CNIC in the format XXXXX-XXXXXXX-X."))


def mask_cnic(value: str) -> str:
    if not value or len(value) < 4:
        return ""
    return f"*****-*******-{value[-1]}" if CNIC_RE.match(value) else "*" * (len(value) - 4) + value[-4:]


def is_synthetic_cnic(value: str) -> bool:
    return bool(value) and value.startswith(DEMO_CNIC_PREFIX)


def normalize_pk_mobile(value: str) -> str:
    """Normalise Pakistani mobile numbers to E.164 (+923XXXXXXXXX).

    Accepts 03XXXXXXXXX, 3XXXXXXXXX, 923XXXXXXXXX, +923XXXXXXXXX and 00923XXXXXXXXX with spaces/dashes.
    """
    raw = re.sub(r"[\s\-()]", "", value or "")
    if raw.startswith("+"):
        raw = raw[1:]
    if raw.startswith("0092"):
        raw = raw[4:]
    elif raw.startswith("92"):
        raw = raw[2:]
    elif raw.startswith("0"):
        raw = raw[1:]
    if not re.fullmatch(r"3\d{9}", raw):
        raise ValidationError(_("Enter a valid Pakistani mobile number, e.g. 0300-1234567."))
    return "+92" + raw


def mask_mobile(value: str) -> str:
    if not value:
        return ""
    return value[:5] + "*****" + value[-2:]


def mask_email(value: str) -> str:
    if not value or "@" not in value:
        return ""
    local, domain = value.split("@", 1)
    return (local[0] + "***" if local else "***") + "@" + domain
