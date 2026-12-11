#!/usr/bin/env bash
# Garbage-collects unreferenced blobs. Safest while no one is pushing.
set -euo pipefail
. "$(dirname "$0")/lib.sh"; init_docker
du -sh "$ROOT/data" 2>/dev/null | sed 's/^/Before: /'
$D exec private-registry registry garbage-collect --delete-untagged /etc/docker/registry/config.yml
du -sh "$ROOT/data" 2>/dev/null | sed 's/^/After:  /'
