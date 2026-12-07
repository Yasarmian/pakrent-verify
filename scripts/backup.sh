#!/usr/bin/env bash
# Back up the PostgreSQL database and private media into a timestamped folder with a SHA-256 manifest.
# Usage: DATABASE_URL=postgres://... PRIVATE_MEDIA_ROOT=/path scripts/backup.sh /backups
# For S3-compatible storage use the provider's versioning / replication instead of the media step.
set -euo pipefail
DEST_ROOT="${1:?usage: backup.sh DEST_DIR}"
: "${DATABASE_URL:?DATABASE_URL must be set}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
DEST="$DEST_ROOT/pakrent-$STAMP"
mkdir -p "$DEST"
umask 077
pg_dump --format=custom --no-owner --no-privileges --dbname="$DATABASE_URL" --file="$DEST/database.dump"
if [[ -n "${PRIVATE_MEDIA_ROOT:-}" && -d "$PRIVATE_MEDIA_ROOT" ]]; then
  tar -C "$PRIVATE_MEDIA_ROOT" -czf "$DEST/private_media.tar.gz" .
fi
(cd "$DEST" && sha256sum ./* > MANIFEST.sha256)
echo "$DEST"
