"""Audit log: append-only at the database level and tamper-evident through the hash chain."""
import pytest
from django.db import connection, transaction

from apps.audit import services as audit
from apps.audit.models import AuditLog

pytestmark = pytest.mark.django_db


def test_chain_verifies(active):
    ok, count, bad = audit.verify_chain()
    assert ok and count > 20 and bad is None


def test_update_and_delete_blocked(people):
    entry = audit.record("test.event", actor=people["tenant"])
    with pytest.raises(Exception):
        with transaction.atomic():
            AuditLog.objects.filter(pk=entry.pk).update(action="tampered")
    with pytest.raises(Exception):
        with transaction.atomic():
            AuditLog.objects.filter(pk=entry.pk).delete()


def test_tampering_detected(people):
    for i in range(3):
        audit.record("test.event", metadata={"i": i})
    target = AuditLog.objects.order_by("id")[1]
    with connection.cursor() as cur:  # simulate an attacker with DBA rights disabling the trigger
        cur.execute("ALTER TABLE audit_auditlog DISABLE TRIGGER USER")
        cur.execute("UPDATE audit_auditlog SET action = 'tampered' WHERE id = %s", [target.pk])
        cur.execute("ALTER TABLE audit_auditlog ENABLE TRIGGER USER")
    ok, _count, bad = audit.verify_chain()
    assert not ok and bad == target.pk


def test_sensitive_metadata_dropped(people):
    entry = audit.record("test.event", metadata={"password": "x", "otp_code": "123456", "cnic": "00000-1",
                                                 "mobile": "0300", "status": "ok"})
    assert entry.metadata == {"status": "ok"}


def test_checkpoint_signature(people):
    audit.record("test.event")
    cp = audit.create_checkpoint()
    assert audit.verify_checkpoint(cp)
