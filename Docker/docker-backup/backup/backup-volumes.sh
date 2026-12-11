#!/bin/bash
# Archive every Docker volume mounted under $SOURCE_DIR (one .tar.gz per volume).
# Usage: backup-volumes.sh [weekly] [monthly]
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
. "$SCRIPT_DIR/common.sh"

TS="$(date +%Y%m%d_%H%M%S)"
found=0

for dir in "$SOURCE_DIR"/*/; do
  [ -d "$dir" ] || continue
  found=1
  name="$(basename "$dir")"
  NAME="${name}_${TS}.tar.gz"
  OUT="$VOL_DIR/daily/$NAME"

  log "Archiving volume '$name' ..."
  rc=0
  tar -czf "$OUT.partial" -C "$dir" . || rc=$?
  # tar exit code 1 only means "a file changed while reading": normal for live data
  if [ "$rc" -gt 1 ]; then rm -f "$OUT.partial"; die "tar failed for '$name' (exit $rc)"; fi

  tar -tzf "$OUT.partial" >/dev/null || { rm -f "$OUT.partial"; die "archive for '$name' is corrupt"; }
  mv "$OUT.partial" "$OUT"
  (cd "$VOL_DIR/daily" && sha256sum "$NAME" > "$NAME.sha256")
  promote "$OUT" "$@"
  log "OK volume backup: $NAME ($(du -h "$OUT" | cut -f1))"
done

[ "$found" = "1" ] || log "WARNING: no volumes found under $SOURCE_DIR"
