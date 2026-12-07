#!/usr/bin/env bash
# Restore a backup made by backup.sh into an EMPTY database (and optional media folder), verifying checksums first.
# Usage: TARGET_DATABASE_URL=postgres://.../new_db [TARGET_MEDIA_ROOT=/path] scripts/restore.sh /backups/pakrent-...
# After restoring, run: python manage.py migrate --check && python manage.py verify_audit_chain
set -euo pipefail
SRC="${1:?usage: restore.sh BACKUP_DIR}"
: "${TARGET_DATABASE_URL:?TARGET_DATABASE_URL must be set}"
(cd "$SRC" && sha256sum --check --quiet MANIFEST.sha256)
pg_restore --no-owner --no-privileges --exit-on-error --dbname="$TARGET_DATABASE_URL" "$SRC/database.dump"
if [[ -n "${TARGET_MEDIA_ROOT:-}" && -f "$SRC/private_media.tar.gz" ]]; then
  mkdir -p "$TARGET_MEDIA_ROOT"
  tar -C "$TARGET_MEDIA_ROOT" -xzf "$SRC/private_media.tar.gz"
fi
echo "restored from $SRC"
