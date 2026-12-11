#!/bin/bash
# Backup rotation (grandfather-father-son): keep N daily, N weekly, N monthly copies.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
. "$SCRIPT_DIR/common.sh"

log "Rotating: keep daily=$KEEP_DAILY weekly=$KEEP_WEEKLY monthly=$KEEP_MONTHLY"
for tier in daily weekly monthly; do
  var="KEEP_${tier^^}"
  keep="${!var}"
  rotate_dir "$PG_DIR/$tier" "$keep"
  rotate_dir "$VOL_DIR/$tier" "$keep"
done

# Clean up leftovers from interrupted runs
find "$BACKUP_ROOT" -name '*.partial' -mmin +60 -delete 2>/dev/null || true
log "Rotation finished"
