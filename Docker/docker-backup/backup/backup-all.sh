#!/bin/bash
# Full run: database backup + volume backups + rotation. This is what cron calls.
# Usage: backup-all.sh [weekly] [monthly]
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
. "$SCRIPT_DIR/common.sh"

# Simple lock so two runs never overlap
LOCK="/tmp/backup.lock"
if ! mkdir "$LOCK" 2>/dev/null; then
  log "Another backup is already running, skipping"
  exit 0
fi
trap 'rmdir "$LOCK"' EXIT

log "===== Backup run started ====="
if "$SCRIPT_DIR/backup-db.sh" "$@" && "$SCRIPT_DIR/backup-volumes.sh" "$@" && "$SCRIPT_DIR/rotate.sh"; then
  touch "$LOG_DIR/last_backup_ok"
  log "===== Backup run finished successfully ====="
else
  log "===== Backup run FAILED ====="
  notify "Backup FAILED on $(hostname) at $(date '+%F %T')"
  exit 1
fi
