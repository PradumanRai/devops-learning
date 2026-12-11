#!/bin/bash
# Restore test: a backup you have never restored is only a hope.
# Restores the newest database dump into a throw-away database and the newest volume
# archives into a temp folder, runs sanity checks, then cleans everything up.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
. "$SCRIPT_DIR/common.sh"
require_pg

CHECK_TABLE="${RESTORE_TEST_TABLE:-customers}"
CHECK_MIN_ROWS="${RESTORE_TEST_MIN_ROWS:-1}"
TEST_DB="restore_test_$(date +%s)"
TMP="$(mktemp -d)"
FAILED=0

fail() { log "FAIL: $*"; FAILED=1; }
cleanup() {
  dropdb --maintenance-db=postgres --if-exists "$TEST_DB" >/dev/null 2>&1 || true
  rm -rf "$TMP"
}
trap cleanup EXIT

log "===== Restore test started ====="

# ---------- 1. Database ----------
DUMP="$(latest_backup "$PG_DIR/daily" "$POSTGRES_DB" "dump")"
if [ -z "$DUMP" ]; then
  fail "no database backup found"
else
  log "Testing $(basename "$DUMP")"
  verify_checksum "$DUMP" || fail "checksum mismatch"

  createdb --maintenance-db=postgres "$TEST_DB"
  if pg_restore --no-owner --no-privileges -d "$TEST_DB" "$DUMP" 2>"$TMP/restore.err"; then
    q="SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE'"
    live_tables="$(psql -d "$POSTGRES_DB" -tAc "$q")"
    restored_tables="$(psql -d "$TEST_DB" -tAc "$q")"
    log "Tables: live=$live_tables restored=$restored_tables"
    [ "$live_tables" = "$restored_tables" ] || fail "table count differs between live and restored database"

    for t in $(psql -d "$TEST_DB" -tAc "SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY 1"); do
      r="$(psql -d "$TEST_DB" -tAc "SELECT count(*) FROM \"$t\"")"
      l="$(psql -d "$POSTGRES_DB" -tAc "SELECT count(*) FROM \"$t\"" || echo '?')"
      log "  table $t: restored_rows=$r live_rows_now=$l"
    done

    rows="$(psql -d "$TEST_DB" -tAc "SELECT count(*) FROM \"$CHECK_TABLE\"" 2>/dev/null || echo 0)"
    if [ "$rows" -ge "$CHECK_MIN_ROWS" ]; then
      log "Sanity check passed: '$CHECK_TABLE' has $rows rows (minimum $CHECK_MIN_ROWS)"
    else
      fail "sanity check: '$CHECK_TABLE' has $rows rows, expected at least $CHECK_MIN_ROWS"
    fi
  else
    fail "pg_restore failed: $(head -n 3 "$TMP/restore.err" | tr '\n' ' ')"
  fi
fi

# ---------- 2. Volumes ----------
vol_found=0
prefixes="$(ls -1 "$VOL_DIR/daily" 2>/dev/null | grep -E "_${TS_REGEX}\.tar\.gz$" \
            | sed -E "s/_${TS_REGEX}\.tar\.gz$//" | sort -u || true)"
for p in $prefixes; do
  vol_found=1
  ARCHIVE="$(latest_backup "$VOL_DIR/daily" "$p" "tar\.gz")"
  log "Testing $(basename "$ARCHIVE")"
  verify_checksum "$ARCHIVE" || { fail "checksum mismatch for $p"; continue; }
  mkdir -p "$TMP/vol_$p"
  if tar -xzf "$ARCHIVE" -C "$TMP/vol_$p"; then
    n="$(find "$TMP/vol_$p" -type f | wc -l)"
    if [ "$n" -gt 0 ]; then log "Volume '$p' extracted OK: $n files"; else fail "volume '$p' archive is empty"; fi
  else
    fail "could not extract archive for volume '$p'"
  fi
done
[ "$vol_found" = "1" ] || log "NOTE: no volume backups to test"

# ---------- Result ----------
if [ "$FAILED" = "0" ]; then
  touch "$LOG_DIR/last_restore_test_ok"
  log "===== Restore test PASSED ====="
else
  notify "Restore test FAILED on $(hostname) at $(date '+%F %T')"
  log "===== Restore test FAILED ====="
  exit 1
fi
