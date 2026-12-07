"""Scenario 23: malicious or malformed files are rejected or quarantined."""
import io

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from apps.audit.models import SecurityEvent
from apps.core import scenario
from apps.core.exceptions import DomainError
from apps.documents.services import store_document, validate_upload
from integrations.storage.scanner import EICAR

pytestmark = pytest.mark.django_db


def _pdf_with(payload: bytes):
    base = scenario.pdf_upload().read()
    return SimpleUploadedFile("evidence.pdf", base.replace(b"%%EOF", payload + b"\n%%EOF"),
                              content_type="application/pdf")


def test_eicar_pdf_quarantined(people):
    doc = store_document(_pdf_with(EICAR), category="OTHER", uploaded_by=people["landlord"])
    assert doc.scan_status == "QUARANTINED"
    assert SecurityEvent.objects.filter(kind="UPLOAD_REJECTED").exists()


def test_pdf_javascript_quarantined(people):
    doc = store_document(_pdf_with(b"<< /S /JavaScript /JS (app.alert(1)) >>"), category="OTHER",
                         uploaded_by=people["landlord"])
    assert doc.scan_status == "QUARANTINED"


def test_quarantined_file_not_downloadable(client, people):
    doc = store_document(_pdf_with(EICAR), category="OTHER", uploaded_by=people["landlord"])
    client.force_login(people["landlord"])
    assert client.get(f"/documents/stored/{doc.pk}/").status_code == 404


@pytest.mark.parametrize("name,content,ctype", [
    ("virus.exe", b"MZ\x90\x00", "application/octet-stream"),
    ("cnic.png", b"MZ\x90\x00" + b"\x00" * 64, "image/png"),          # executable disguised as an image
    ("doc.pdf", b"<html><script>alert(1)</script></html>", "application/pdf"),
    ("photo.jpg", b"", "image/jpeg"),
    ("scan.svg", b"<svg onload=alert(1)>", "image/svg+xml"),
])
def test_invalid_files_rejected(name, content, ctype):
    with pytest.raises(DomainError):
        validate_upload(SimpleUploadedFile(name, content, content_type=ctype))


def test_oversized_file_rejected(settings):
    settings.MAX_UPLOAD_SIZE_BYTES = 1024
    with pytest.raises(DomainError):
        validate_upload(SimpleUploadedFile("big.pdf", b"%PDF-1.4" + b"0" * 2048 + b"%%EOF"))


def test_image_metadata_stripped():
    img = Image.new("RGB", (20, 20), (1, 2, 3))
    exif = Image.Exif()
    exif[0x010F] = "SyntheticCameraMaker"
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif)
    assert b"SyntheticCameraMaker" in buf.getvalue()
    data, ext, _mime = validate_upload(SimpleUploadedFile("p.jpg", buf.getvalue(), content_type="image/jpeg"))
    assert ext == "jpg" and b"SyntheticCameraMaker" not in data
