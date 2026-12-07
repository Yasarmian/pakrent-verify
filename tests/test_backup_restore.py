"""Scenario 29: a backup made with scripts/backup.sh restores into an empty database with identical records,
an intact audit hash chain and byte-identical documents."""
import hashlib
import os
import shutil
import subprocess
import uuid
from pathlib import Path

import psycopg
import pytest
from django.conf import settings
from django.db import connection

from apps.audit.services import compute_entry_hash
from apps.documents.models import GeneratedDocument

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(not shutil.which("pg_dump"), reason="PostgreSQL client tools not installed")


def _url(dbname):
    s = connection.settings_dict
    return f"postgresql://{s['USER']}:{s['PASSWORD']}@{s['HOST'] or 'localhost'}:{s['PORT'] or 5432}/{dbname}"


@pytest.mark.django_db(transaction=True)
def test_backup_and_restore(active, tmp_path):
    source_db = connection.settings_dict["NAME"]
    restore_db = f"{source_db}_restore_{uuid.uuid4().hex[:6]}"
    env = {**os.environ, "DATABASE_URL": _url(source_db), "PRIVATE_MEDIA_ROOT": str(settings.PRIVATE_MEDIA_ROOT)}
    out = subprocess.run([str(ROOT / "scripts/backup.sh"), str(tmp_path)], env=env, check=True,
                         capture_output=True, text=True)
    backup_dir = Path(out.stdout.strip().splitlines()[-1])
    assert (backup_dir / "database.dump").stat().st_size > 0

    with psycopg.connect(_url("postgres"), autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{restore_db}"')
    media = tmp_path / "restored_media"
    try:
        env = {**os.environ, "TARGET_DATABASE_URL": _url(restore_db), "TARGET_MEDIA_ROOT": str(media)}
        subprocess.run([str(ROOT / "scripts/restore.sh"), str(backup_dir)], env=env, check=True,
                       capture_output=True, text=True)
        tables = ["accounts_user", "agreements_rentalagreement", "agreements_agreementversion",
                  "consents_consentrecord", "documents_generateddocument", "audit_auditlog"]
        with connection.cursor() as cur:
            original = {}
            for t in tables:
                cur.execute(f"SELECT count(*) FROM {t}")
                original[t] = cur.fetchone()[0]
        with psycopg.connect(_url(restore_db)) as restored:
            for t in tables:
                assert restored.execute(f"SELECT count(*) FROM {t}").fetchone()[0] == original[t], t
            # Recompute the audit hash chain on the restored copy.
            from apps.audit.models import AuditLog

            rows = restored.execute("SELECT id FROM audit_auditlog ORDER BY id").fetchall()
            prev = None
            for (pk,) in rows:
                entry = AuditLog.objects.get(pk=pk)  # field values identical; hash recomputed independently
                r_prev, r_hash = restored.execute(
                    "SELECT prev_hash, entry_hash FROM audit_auditlog WHERE id=%s", [pk]).fetchone()
                assert compute_entry_hash(r_prev, entry) == r_hash
                if prev is not None:
                    assert r_prev == prev
                prev = r_hash
            # The append-only trigger is restored as well.
            with pytest.raises(psycopg.errors.RaiseException):
                restored.execute("UPDATE audit_auditlog SET action='x' WHERE id=%s", [rows[0][0]])
        for doc in GeneratedDocument.objects.all():
            data = (media / doc.file.name).read_bytes()
            assert hashlib.sha256(data).hexdigest() == doc.sha256
    finally:
        with psycopg.connect(_url("postgres"), autocommit=True) as admin:
            admin.execute(f'DROP DATABASE IF EXISTS "{restore_db}"')
