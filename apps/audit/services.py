"""Audit trail and security-event recording."""
import hashlib
import hmac

from django.conf import settings
from django.db import connection, transaction
from django.utils import timezone

from apps.core.crypto import canonical_json
from apps.core.logging import get_correlation_id

from .models import AuditCheckpoint, AuditLog, SecurityEvent

GENESIS_HASH = "0" * 64
_SENSITIVE_KEYS = ("password", "otp", "code", "cnic", "token", "secret", "key", "mobile", "phone")
_LOCK_ID = 74_2014  # advisory-lock id used to serialise chain appends


def _sanitize(metadata):
    clean = {}
    for k, v in (metadata or {}).items():
        if any(s in k.lower() for s in _SENSITIVE_KEYS):
            continue
        clean[k] = v if isinstance(v, (int, float, bool, type(None))) else str(v)[:200]
    return clean


def _hash_payload(entry: AuditLog) -> dict:
    return {
        "event_id": str(entry.event_id), "actor": str(entry.actor_id or ""), "actor_role": entry.actor_role,
        "action": entry.action, "target_type": entry.target_type, "target_id": entry.target_id,
        "target_ref": entry.target_ref, "outcome": entry.outcome, "correlation_id": entry.correlation_id,
        "ip_prefix": entry.ip_prefix, "metadata": entry.metadata, "created_at": entry.created_at.isoformat(),
    }


def compute_entry_hash(prev_hash: str, entry: AuditLog) -> str:
    return hashlib.sha256((prev_hash + canonical_json(_hash_payload(entry))).encode()).hexdigest()


def record(action, *, actor=None, target=None, target_type="", target_id="", target_ref="", outcome="SUCCESS",
           actor_role="", metadata=None, request=None):
    """Append an audit record. Safe to call inside or outside a transaction."""
    from apps.core.ratelimit import truncated_ip

    if target is not None:
        target_type = target_type or target._meta.label_lower
        target_id = target_id or str(target.pk)
        target_ref = target_ref or getattr(target, "reference", "") or ""
    if actor is not None and not getattr(actor, "is_authenticated", False):
        actor = None
    with transaction.atomic():
        if connection.vendor == "postgresql":
            with connection.cursor() as cur:
                cur.execute("SELECT pg_advisory_xact_lock(%s)", [_LOCK_ID])
        last = AuditLog.objects.order_by("-id").values_list("entry_hash", flat=True).first()
        entry = AuditLog(
            actor=actor,
            actor_label=(actor.masked_email if actor else "anonymous/system"),
            actor_role=actor_role or (",".join(sorted(actor.approved_role_codes()))[:32] if actor else ""),
            action=action, target_type=target_type, target_id=str(target_id)[:64], target_ref=str(target_ref)[:80],
            outcome=outcome, correlation_id=(getattr(request, "correlation_id", None) or get_correlation_id())[:64],
            ip_prefix=truncated_ip(request) if request is not None else "",
            metadata=_sanitize(metadata), created_at=timezone.now(), prev_hash=last or GENESIS_HASH,
        )
        entry.entry_hash = compute_entry_hash(entry.prev_hash, entry)
        entry.save(force_insert=True)
    if outcome == "DENIED":
        # The audit row above is rolled back if the caller's transaction fails; the security event is not.
        security_event(SecurityEvent.Kind.ACCESS_DENIED, user=actor, request=request, severity="WARNING",
                       details={"action": action, "target_type": target_type, "target_ref": str(target_ref)[:80]})
    return entry


def security_event(kind, *, user=None, request=None, severity="INFO", details=None):
    """Persist a security event on the independent "side" connection so it survives a rollback of the caller's
    transaction. Falls back to the main connection when the side write cannot be made (e.g. the user row itself
    is still uncommitted, which fails the deferred foreign-key check)."""
    from django.db import DatabaseError

    from apps.core.ratelimit import truncated_ip

    event = SecurityEvent(kind=kind, severity=severity, user=user if (user and user.pk) else None,
                          ip_prefix=truncated_ip(request) if request is not None else "", details=_sanitize(details))
    if getattr(settings, "SECURITY_EVENTS_SIDE_CONNECTION", False) and transaction.get_connection().in_atomic_block:
        try:
            with transaction.atomic(using="side"):
                event.save(using="side", force_insert=True)
            return event
        except DatabaseError:
            event.pk = None
    event.save(using="default", force_insert=True)
    return event


def verify_chain():
    """Return (ok, checked_count, first_bad_id)."""
    prev = GENESIS_HASH
    count = 0
    for entry in AuditLog.objects.order_by("id").iterator(chunk_size=2000):
        if entry.prev_hash != prev or compute_entry_hash(prev, entry) != entry.entry_hash:
            return False, count, entry.id
        prev = entry.entry_hash
        count += 1
    return True, count, None


def sign_checkpoint(last_id, last_hash, count):
    msg = f"{last_id}:{last_hash}:{count}".encode()
    return hmac.new(settings.AUDIT_CHECKPOINT_KEY.encode(), msg, hashlib.sha256).hexdigest()


def create_checkpoint():
    last = AuditLog.objects.order_by("-id").first()
    if not last:
        return None
    count = AuditLog.objects.count()
    return AuditCheckpoint.objects.create(
        last_entry_id=last.id, last_entry_hash=last.entry_hash, entry_count=count,
        signature=sign_checkpoint(last.id, last.entry_hash, count),
    )


def verify_checkpoint(cp: AuditCheckpoint) -> bool:
    if not hmac.compare_digest(cp.signature, sign_checkpoint(cp.last_entry_id, cp.last_entry_hash, cp.entry_count)):
        return False
    row = AuditLog.objects.filter(id=cp.last_entry_id).values_list("entry_hash", flat=True).first()
    return row == cp.last_entry_hash
