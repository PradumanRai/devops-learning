#!/usr/bin/env bash
# Stops everything. Add --purge to also delete all stored logs (the esdata volume).
set -euo pipefail
. "$(dirname "$0")/lib.sh"; cd "$ROOT"
$COMPOSE -f docker-compose.apps.yml down
if [ "${1:-}" = "--purge" ]; then $COMPOSE -f docker-compose.yml down -v; else $COMPOSE -f docker-compose.yml down; fi
