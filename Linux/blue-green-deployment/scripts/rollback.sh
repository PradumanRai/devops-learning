#!/usr/bin/env bash
# Instantly send traffic back to the previous color
set -euo pipefail
source "$(dirname "$0")/lib.sh"
PREV=$(get_previous)
[ -n "$PREV" ] || { echo "No previous environment recorded - nothing to roll back to"; exit 1; }

echo "Rolling back to $PREV"
if ! wait_healthy "$PREV" 4 2>/dev/null; then
  echo "$PREV not running/healthy - starting it"
  $DC --profile "$PREV" up -d "$PREV"
  wait_healthy "$PREV" 60 || { echo "ROLLBACK FAILED: $PREV unhealthy"; exit 1; }
fi
./scripts/switch.sh "$PREV"
verify_traffic 5 && echo "Rollback complete: $PREV is live"
