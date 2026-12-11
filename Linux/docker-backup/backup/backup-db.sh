#!/bin/bash
# Dump the PostgreSQL database (custom format, compressed), verify it, checksum it.
# Usage: backup-db.sh [weekly] [monthly]   (extra tiers to copy into, optional)
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
. "$SCRIPT_DIR/common.sh"
require_pg

TS="$(date +%Y%m%d_%H%M%S)"
NAME="${POSTGRES_DB}_${TS}.dump"
OUT="$PG_DIR/daily/$NAME"

log "Dumping database '$POSTGRES_DB' from $POSTGRES_HOST:$POSTGRES_PORT ..."
# Write to a .partial file first so a crash never leaves a half-written "good" backup
pg_dump --format=custom --file="$OUT.partial" || { rm -f "$OUT.partial"; die "pg_dump failed"; }

# The dump must be readable by pg_restore, otherwise it is not a real backup
pg_restore --list "$OUT.partial" >/dev/null || { rm -f "$OUT.partial"; die "dump failed verification"; }

mv "$OUT.partial" "$OUT"
(cd "$PG_DIR/daily" && sha256sum "$NAME" > "$NAME.sha256")
promote "$OUT" "$@"
log "OK database backup: $NAME ($(du -h "$OUT" | cut -f1))"
