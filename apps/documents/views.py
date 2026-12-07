"""Authorised downloads and the public verification pages."""
import json
import re

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import F
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from apps.audit import services as audit
from apps.core import authz, ratelimit
from apps.core.exceptions import DomainError

from . import generation, services
from .models import DocumentVerificationToken, GeneratedDocument, StoredDocument


def _authorize(request, obj):
    ok = (authz.can_access_generated_document(request.user, obj) if isinstance(obj, GeneratedDocument)
          else authz.can_access_stored_document(request.user, obj))
    if not ok:
        audit.record("document.access", actor=request.user, target_type=obj._meta.label_lower, target_id=str(obj.pk),
                     outcome="DENIED", request=request)
        raise Http404  # never confirm existence to unauthorised users
    services.assert_downloadable(obj)


@login_required
def stored_link(request, pk):
    doc = get_object_or_404(StoredDocument, pk=pk)
    try:
        _authorize(request, doc)
    except DomainError as exc:
        raise Http404 from exc
    return redirect("documents:download", token=services.issue_download_token(request.user, doc))


@login_required
def generated_link(request, pk):
    doc = get_object_or_404(GeneratedDocument, pk=pk)
    _authorize(request, doc)
    return redirect("documents:download", token=services.issue_download_token(request.user, doc))


@login_required
@never_cache
def download(request, token):
    """Short-lived (5 min), user-bound link. Re-checks authorisation, logs access, then streams or redirects to a
    pre-signed private-storage URL."""
    try:
        doc = services.resolve_download_token(token, request.user)
        _authorize(request, doc)
    except DomainError as exc:
        raise Http404 from exc
    return serve_document(request, doc)


def serve_document(request, doc):
    """Stream an already-authorised document (shared by the web download view and the API)."""
    sensitive = isinstance(doc, StoredDocument) and doc.identity_id is not None
    audit.record("document.downloaded", actor=request.user, target_type=doc._meta.label_lower, target_id=str(doc.pk),
                 request=request, metadata={"sensitive": sensitive,
                                            "category": getattr(doc, "category", getattr(doc, "doc_type", ""))})
    storage = doc.file.storage
    if hasattr(storage, "bucket_name"):  # S3-compatible: pre-signed URL valid for 5 minutes
        return redirect(storage.url(doc.file.name))
    ext = doc.file.name.rsplit(".", 1)[-1]
    if isinstance(doc, GeneratedDocument):
        filename = f"{doc.agreement.reference}-{doc.doc_type.lower()}-v{doc.version.version_number}.pdf"
    else:
        filename = f"{re.sub(r'[^A-Za-z0-9_-]', '_', doc.display_name)}.{ext}"
    resp = FileResponse(doc.file.open("rb"), as_attachment=True, filename=filename,
                        content_type=getattr(doc, "content_type", "application/pdf"))
    resp["Cache-Control"] = "no-store, private"
    resp["X-Content-Type-Options"] = "nosniff"
    return resp


# ---------------------------------------------------------------- public verification
def _throttled(request, bucket):
    if not ratelimit.hit(bucket, ratelimit.client_ip(request), 30, 60):
        audit.security_event("RATE_LIMITED", request=request, severity="WARNING", details={"bucket": bucket})
        return True
    return False


def verify_index(request):
    token = (request.GET.get("token") or "").strip()
    if token:
        m = re.search(r"/verify/agreement/([A-Za-z0-9_\-]+)/?", token)
        return redirect("verify:agreement", token=m.group(1) if m else token)
    return render(request, "verify/index.html")


@never_cache
def verify_agreement(request, token):
    if _throttled(request, "verify"):
        return render(request, "verify/result.html", {"throttled": True}, status=429)
    if not re.fullmatch(r"[A-Za-z0-9_\-]{20,64}", token or ""):
        return render(request, "verify/result.html", {"not_found": True}, status=404)
    tok = generation.lookup_token(token)
    if tok is None or not tok.is_active:
        audit.record("verify.lookup", outcome="FAILURE", request=request)
        return render(request, "verify/result.html", {"not_found": True}, status=404)
    DocumentVerificationToken.objects.filter(pk=tok.pk).update(check_count=F("check_count") + 1,
                                                                 last_checked_at=timezone.now())
    return render(request, "verify/result.html", {"info": generation.public_status(tok.document)})


@require_POST
def verify_hash(request):
    """Compare a browser-computed SHA-256 with registered artifacts. Only the hash is sent, never the file."""
    if _throttled(request, "verify-hash"):
        return JsonResponse({"match": False, "message": "Too many checks. Please wait a minute."}, status=429)
    try:
        sha = json.loads(request.body or b"{}").get("sha256", "")
    except (ValueError, AttributeError):
        sha = ""
    if not re.fullmatch(r"[0-9a-f]{64}", sha or ""):
        return JsonResponse({"match": False, "message": "Invalid hash."}, status=400)
    doc = GeneratedDocument.objects.filter(sha256=sha).select_related("agreement", "version").first()
    if doc is None:
        return JsonResponse({"match": False, "message": "No registered PakRent Verify document has this exact "
                                                        "fingerprint. The file may have been modified."})
    info = generation.public_status(doc)
    return JsonResponse({"match": True, "message": f"MATCH: unmodified copy of {info['document_type']} for "
                                                   f"{info['agreement_reference']} (version {info['document_version']}, "
                                                   f"status: {info['document_status']}).", "document": info})
