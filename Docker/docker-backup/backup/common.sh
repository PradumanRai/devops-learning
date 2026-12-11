#!/bin/bash
# Shared settings and helper functions. Sourced by every other script.
set -euo pipefail

# Cron does not pass container env vars to jobs, so the entrypoint saves them here.
[ -f /etc/backup.env ] && . /etc/backup.env || true

BACKUP_ROOT="${BACKUP_ROOT:-/backups}"
SOURCE_DIR="${SOURCE_DIR:-/source}"      # every folder mounted here is backed up as one volume
PG_DIR="$BACKUP_ROOT/postgres"
VOL_DIR="$BACKUP_ROOT/volumes"
LOG_DIR="$BACKUP_ROOT/logs"

# Retention (how many copies to keep in each tier)
KEEP_DAILY="${KEEP_DAILY:-7}"
KEEP_WEEKLY="${KEEP_WEEKLY:-4}"
KEEP_MONTHLY="${KEEP_MONTHLY:-6}"

POSTGRES_HOST="${POSTGRES_HOST:-db}"
POSTGRES_PORT="${POSTGRES_PORT:-5432}"
export PGHOST="$POSTGRES_HOST" PGPORT="$POSTGRES_PORT"
export PGUSER="${POSTGRES_USER:-}" PGPASSWORD="${POSTGRES_PASSWORD:-}" PGDATABASE="${POSTGRES_DB:-}"

mkdir -p "$PG_DIR"/{daily,weekly,monthly} "$VOL_DIR"/{daily,weekly,monthly} "$LOG_DIR"

TS_REGEX='[0-9]{8}_[0-9]{6}'

log() { printf '[%s] [%s] %s\n' "$(date '+%F %T')" "$(basename "$0")" "$*" | tee -a "$LOG_DIR/backup.log"; }
die() { log "ERROR: $*"; exit 1; }

require_pg() {
  [ -n "${POSTGRES_DB:-}" ] && [ -n "${POSTGRES_USER:-}" ] && [ -n "${POSTGRES_PASSWORD:-}" ] \
    || die "POSTGRES_DB, POSTGRES_USER and POSTGRES_PASSWORD must be set"
}

# Optional alert: set NOTIFY_WEBHOOK_URL to a Slack/Discord/Teams-style incoming webhook
notify() {
  [ -n "${NOTIFY_WEBHOOK_URL:-}" ] || return 0
  curl -fsS -m 10 -X POST -H 'Content-Type: application/json' \
    -d "{\"text\":\"[docker-backup] $1\"}" "$NOTIFY_WEBHOOK_URL" >/dev/null 2>&1 || true
}

# promote <file> [tier...]  -> copy a fresh daily backup into weekly/ and monthly/ when due.
# Sundays go to weekly/, the 1st of the month goes to monthly/. Extra tiers can be forced
# from the command line (handy for testing rotation).
promote() {
  local file="$1"; shift
  local name base t
  name="$(basename "$file")"
  base="$(dirname "$(dirname "$file")")"
  local tiers=("$@")
  [ "$(date +%u)" = "7" ]  && tiers+=(weekly)
  [ "$(date +%d)" = "01" ] && tiers+=(monthly)
  for t in "${tiers[@]}"; do
    case "$t" in weekly|monthly) ;; *) continue ;; esac
    cp "$file" "$base/$t/$name"
    [ -f "$file.sha256" ] && cp "$file.sha256" "$base/$t/$name.sha256"
    log "Promoted $name to $t/"
  done
}

# rotate_dir <dir> <keep>  -> keep the newest <keep> backups per prefix (per database / per volume)
rotate_dir() {
  local dir="$1" keep="$2" p f
  [ -d "$dir" ] || return 0
  local prefixes
  prefixes="$(ls -1 "$dir" | grep -E "_${TS_REGEX}\.(dump|tar\.gz)$" \
              | sed -E "s/_${TS_REGEX}\.(dump|tar\.gz)$//" | sort -u || true)"
  for p in $prefixes; do
    ls -1 "$dir" | grep -E "^${p}_${TS_REGEX}\.(dump|tar\.gz)$" | sort -r | tail -n +"$((keep + 1))" \
      | while read -r f; do
          rm -f "$dir/$f" "$dir/$f.sha256"
          log "Rotated out: $(basename "$dir")/$f"
        done || true
  done
}

# latest_backup <dir> <prefix> <ext>  -> path of newest matching file (empty if none)
latest_backup() {
  local dir="$1" prefix="$2" ext="$3" f
  f="$(ls -1 "$dir" 2>/dev/null | grep -E "^${prefix}_${TS_REGEX}\.${ext}$" | sort | tail -n 1 || true)"
  [ -n "$f" ] && echo "$dir/$f" || true
}

# find_backup <name-or-path> <base>  -> resolve a file name inside daily/weekly/monthly
find_backup() {
  local arg="$1" base="$2" t
  if [ -f "$arg" ]; then echo "$arg"; return 0; fi
  for t in daily weekly monthly; do
    if [ -f "$base/$t/$arg" ]; then echo "$base/$t/$arg"; return 0; fi
  done
  return 1
}

# verify_checksum <file>  -> 0 if OK (or no checksum file), 1 if mismatch
verify_checksum() {
  local file="$1"
  if [ ! -f "$file.sha256" ]; then log "WARNING: no checksum file for $(basename "$file")"; return 0; fi
  (cd "$(dirname "$file")" && sha256sum -c "$(basename "$file").sha256" >/dev/null 2>&1)
}
