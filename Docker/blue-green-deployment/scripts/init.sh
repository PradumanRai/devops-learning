#!/usr/bin/env bash
# First-time setup: start nginx + blue (v1) as the live environment
set -euo pipefail
source "$(dirname "$0")/lib.sh"
VERSION=${1:-v1}
set_env BLUE_VERSION "$VERSION"
echo "upstream app_active { server blue:8080; }" > nginx/upstream/active.conf
echo blue > "$STATE/active"; : > "$STATE/previous"
$DC --profile blue up -d --build blue
wait_healthy blue || { echo "blue failed to become healthy"; exit 1; }
$DC up -d nginx
echo "Live: blue ($VERSION) -> http://localhost:8080"
