#!/usr/bin/env bash
# Stop the idle environment (after you're confident in the new release)
set -euo pipefail
source "$(dirname "$0")/lib.sh"
IDLE=$(other "$(get_active)")
$DC --profile "$IDLE" stop "$IDLE" && echo "Stopped idle environment: $IDLE"
