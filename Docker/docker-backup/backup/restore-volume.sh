#!/bin/bash
# Extract a volume archive into a directory.
#   restore-volume.sh <archive|latest:VOLUME_NAME> <destination_dir> [--force]
# Example: restore-volume.sh latest:appdata /restore/appdata
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
. "$SCRIPT_DIR/common.sh"

usage() { sed -n '2,5p' "$0"; exit 1; }

FORCE=0; args=()
for a in "$@"; do
  case "$a" in
    --force) FORCE=1 ;;
    -h|--help) usage ;;
    *) args+=("$a") ;;
  esac
done
SRC="${args[0]:-}"; DEST="${args[1]:-}"
[ -n "$SRC" ] && [ -n "$DEST" ] || usage

case "$SRC" in
  latest:*) FILE="$(latest_backup "$VOL_DIR/daily" "${SRC#latest:}" "tar\.gz")" ;;
  *)        FILE="$(find_backup "$SRC" "$VOL_DIR" || true)" ;;
esac
[ -n "${FILE:-}" ] && [ -f "$FILE" ] || die "archive not found: $SRC"
verify_checksum "$FILE" || die "checksum mismatch for $(basename "$FILE")"

mkdir -p "$DEST"
if [ -n "$(ls -A "$DEST" 2>/dev/null)" ] && [ "$FORCE" -ne 1 ]; then
  die "destination '$DEST' is not empty (use --force to extract anyway)"
fi

tar -xzf "$FILE" -C "$DEST"
log "OK extracted $(basename "$FILE") -> $DEST ($(find "$DEST" -type f | wc -l) files)"
