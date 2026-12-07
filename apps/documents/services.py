"""Secure document handling: validation, scanning, hashing, private storage and authorised downloads."""
import io
import re

from django.conf import settings
from django.core import signing
from django.core.files.base import ContentFile
from django.utils import timezone
from django.utils.translation import gettext as _
from PIL import Image, UnidentifiedImageError

from apps.audit import services as audit
from apps.audit.models import SecurityEvent
from apps.core.crypto import sha256_bytes
from apps.core.exceptions import AuthorizationError, DomainError
from integrations.storage.scanner import scan_bytes

from .models import GeneratedDocument, StoredDocument

ALLOWED = {"pdf": "application/pdf", "jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png"}
DOWNLOAD_SALT = "pakrent.download"


def sniff_kind(head: bytes):
    if head.startswith(b"%PDF-"):
        return "pdf"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    return None


def _safe_label(name):
    base = name.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    stem = base.rsplit(".", 1)[0] if "." in base else base
    stem = re.sub(r"[^A-Za-z0-9 _\-]", "", stem).strip()[:60]
    return stem or "document"


def validate_upload(uploaded_file):
    """Return (bytes, extension, mime). Raises DomainError for anything not an allowed, well-formed file."""
    name = getattr(uploaded_file, "name", "") or ""
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in ALLOWED:
        raise DomainError(_("Only PDF, JPG, JPEG and PNG files are accepted."), code="file_type")
    size = getattr(uploaded_file, "size", None)
    if size is not None and size > settings.MAX_UPLOAD_SIZE_BYTES:
        raise DomainError(_("File is too large (maximum %(mb)s MB).") % {"mb": settings.MAX_UPLOAD_SIZE_BYTES // 1048576},
                          code="file_size")
    data = uploaded_file.read(settings.MAX_UPLOAD_SIZE_BYTES + 1)
    if len(data) > settings.MAX_UPLOAD_SIZE_BYTES:
        raise DomainError(_("File is too large."), code="file_size")
    if not data:
        raise DomainError(_("The file is empty."), code="file_empty")
    kind = sniff_kind(data[:16])
    expected = {"pdf": "pdf", "jpg": "jpeg", "jpeg": "jpeg", "png": "png"}[ext]
    if kind != expected:
        raise DomainError(_("The file content does not match its extension."), code="file_signature")
    declared = (getattr(uploaded_file, "content_type", "") or "").lower()
    if declared and declared not in ("application/octet-stream", ALLOWED[ext]):
        raise DomainError(_("The file type is not allowed."), code="file_mime")
    if kind in ("jpeg", "png"):
        data = _sanitize_image(data, kind)
    elif b"%%EOF" not in data[-2048:]:
        raise DomainError(_("The PDF appears to be damaged or incomplete."), code="file_corrupt")
    return data, ("jpg" if kind == "jpeg" else kind), ALLOWED[ext]


def _sanitize_image(data, kind):
    """Verify the image decodes and re-encode it, which strips EXIF metadata (e.g. GPS location)."""
    try:
        with Image.open(io.BytesIO(data)) as probe:
            probe.verify()
        with Image.open(io.BytesIO(data)) as img:
            if img.width * img.height > 40_000_000:
                raise DomainError(_("Image dimensions are too large."), code="file_dimensions")
            img = img.convert("RGB") if kind == "jpeg" else img.copy()
            out = io.BytesIO()
            img.save(out, format="JPEG" if kind == "jpeg" else "PNG", quality=90)
            return out.getvalue()
    except (UnidentifiedImageError, OSError, SyntaxError) as exc:
        raise DomainError(_("The image file is invalid or damaged."), code="file_corrupt") from exc


def store_document(uploaded_file, *, category, uploaded_by, request=None, supersedes=None, **owner):
    data, ext, mime = validate_upload(uploaded_file)
    result = scan_bytes(data, "pdf" if ext == "pdf" else "image")
    doc = StoredDocument(category=category, uploaded_by=uploaded_by, display_name=_safe_label(uploaded_file.name),
                         content_type=mime, size_bytes=len(data), sha256=sha256_bytes(data),
                         scan_status=StoredDocument.ScanStatus.CLEAN if result.clean else
                         StoredDocument.ScanStatus.QUARANTINED, scan_detail=result.detail[:255], **owner)
    doc.created_at = timezone.now()
    if supersedes is not None:
        doc.supersedes, doc.version = supersedes, supersedes.version + 1
    prefix = "" if result.clean else "quarantine-"
    doc.file.save(f"{prefix}upload.{ext}", ContentFile(data), save=False)
    doc.save()
    if supersedes is not None:
        StoredDocument.objects.filter(pk=supersedes.pk).update(is_current=False)
    if not result.clean:
        audit.security_event(SecurityEvent.Kind.UPLOAD_REJECTED, user=uploaded_by, request=request, severity="HIGH",
                             details={"document": str(doc.pk), "detail": result.detail})
    audit.record("document.uploaded", actor=uploaded_by, target=doc, request=request,
                 metadata={"category": category, "scan": doc.scan_status, "sha256": doc.sha256})
    return doc


# ---------------------------------------------------------------- authorised download links
def issue_download_token(user, obj):
    kind = "generated" if isinstance(obj, GeneratedDocument) else "stored"
    return signing.dumps({"k": kind, "d": str(obj.pk), "u": str(user.pk)}, salt=DOWNLOAD_SALT)


def resolve_download_token(token, user):
    try:
        data = signing.loads(token, salt=DOWNLOAD_SALT, max_age=settings.SIGNED_DOWNLOAD_MAX_AGE)
    except signing.BadSignature as exc:
        raise DomainError(_("This download link has expired."), code="link_expired") from exc
    if data["u"] != str(user.pk):
        raise AuthorizationError(_("This download link belongs to another user."))
    model = GeneratedDocument if data["k"] == "generated" else StoredDocument
    return model.objects.get(pk=data["d"])


def assert_downloadable(doc):
    if isinstance(doc, StoredDocument) and (doc.scan_status != StoredDocument.ScanStatus.CLEAN or doc.deleted_at):
        raise DomainError(_("This file is quarantined or unavailable."), code="quarantined")
