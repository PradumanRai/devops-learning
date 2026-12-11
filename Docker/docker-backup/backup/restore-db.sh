#!/bin/bash
# Restore a PostgreSQL backup.
#   restore-db.sh <file|latest> [target_db] [--yes]
# Examples:
#   restore-db.sh latest appdb_check      # restore into a NEW database (safe)
#   restore-db.sh latest --yes            # overwrite the live database
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
. "$SCRIPT_DIR/common.sh"
require_pg

usage() { sed -n '2,7p' "$0"; exit 1; }

YES=0; args=()
for a in "$@"; do
  case "$a" in
    --yes|-y) YES=1 ;;
    -h|--help) usage ;;
    *) args+=("$a") ;;
  esac
done
SRC="${args[0]:-}"
TARGET="${args[1]:-$POSTGRES_DB}"
[ -n "$SRC" ] || usage

if [ "$SRC" = "latest" ]; then
  FILE="$(latest_backup "$PG_DIR/daily" "$POSTGRES_DB" "dump")"
else
  FILE="$(find_backup "$SRC" "$PG_DIR" || true)"
fi
[ -n "${FILE:-}" ] && [ -f "$FILE" ] || die "backup file not found: $SRC"

verify_checksum "$FILE" || die "checksum mismatch for $(basename "$FILE"): backup is corrupted"

if [ "$TARGET" = "$POSTGRES_DB" ] && [ "$YES" -ne 1 ]; then
  echo "This will OVERWRITE the live database '$TARGET' with $(basename "$FILE")."
  read -r -p "Type 'yes' to continue: " ans
  [ "$ans" = "yes" ] || { echo "Aborted."; exit 1; }
fi

exists="$(psql -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname='${TARGET}'" || true)"
if [ "$exists" != "1" ]; then
  log "Creating database '$TARGET'"
  createdb --maintenance-db=postgres "$TARGET"
fi

log "Restoring $(basename "$FILE") into '$TARGET' ..."
rc=0
pg_restore --clean --if-exists --no-owner --no-privileges -d "$TARGET" "$FILE" || rc=$?
if [ "$rc" -ne 0 ]; then
  log "WARNING: pg_restore finished with exit code $rc (see messages above)"
  exit "$rc"
fi
log "OK restored into '$TARGET'"
