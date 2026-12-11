#!/bin/bash
# Show every backup that exists, grouped by type and tier.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
. "$SCRIPT_DIR/common.sh"

for kind in postgres volumes; do
  echo "=== $kind ==="
  for tier in daily weekly monthly; do
    d="$BACKUP_ROOT/$kind/$tier"
    files="$(ls -1 "$d" 2>/dev/null | grep -v '\.sha256$' | sort -r || true)"
    count="$(printf '%s' "$files" | grep -c . || true)"
    echo "-- $tier ($count)"
    for f in $files; do
      printf '   %-48s %8s\n' "$f" "$(du -h "$d/$f" | cut -f1)"
    done
  done
done
echo
echo "Total backup size: $(du -sh "$BACKUP_ROOT" | cut -f1)"
[ -f "$LOG_DIR/last_backup_ok" ]       && echo "Last successful backup:       $(date -r "$LOG_DIR/last_backup_ok" '+%F %T')"
[ -f "$LOG_DIR/last_restore_test_ok" ] && echo "Last successful restore test: $(date -r "$LOG_DIR/last_restore_test_ok" '+%F %T')"
exit 0
