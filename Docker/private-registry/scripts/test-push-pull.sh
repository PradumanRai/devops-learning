#!/usr/bin/env bash
# End-to-end test: login, push an image, delete it locally, pull it back, run it.
set -euo pipefail
. "$(dirname "$0")/lib.sh"; init_docker
get_creds
echo "$REGISTRY_PASS" | $D login "$REGISTRY" -u "$REGISTRY_USER" --password-stdin
$D pull alpine:3.20
$D tag alpine:3.20 "$REGISTRY/test/alpine:1.0"
$D push "$REGISTRY/test/alpine:1.0"
$D rmi "$REGISTRY/test/alpine:1.0"
$D pull "$REGISTRY/test/alpine:1.0"
$D run --rm "$REGISTRY/test/alpine:1.0" echo "SUCCESS: image pulled from private registry and ran"
