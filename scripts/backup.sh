#!/bin/sh
# Run from the repository root; BACKUP_DIR must be an encrypted, access-controlled location.
set -eu
: "${BACKUP_DIR:?Set BACKUP_DIR to an encrypted backup directory}"
mkdir -p "$BACKUP_DIR"
stamp=$(date -u +%Y%m%dT%H%M%SZ)
docker compose exec -T postgres pg_dump -U inbox -d inbox --format=custom > "$BACKUP_DIR/postgres-$stamp.dump"
# Use a storage snapshot/replication policy for MinIO rather than copying a live data directory.
printf '%s\n' "PostgreSQL snapshot saved. See README.md for coordinated object-store backups and key recovery."
