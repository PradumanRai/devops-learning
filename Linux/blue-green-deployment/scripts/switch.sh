#!/usr/bin/env bash
# Atomically point nginx at blue|green, validating config before reload
set -euo pipefail
source "$(dirname "$0")/lib.sh"
TARGET=${1:?Usage: switch.sh blue|green}
[[ "$TARGET" =~ ^(blue|green)$ ]] || { echo "color must be blue or green"; exit 2; }

CONF=nginx/upstream/active.conf
cp "$CONF" "$CONF.bak"
echo "upstream app_active { server $TARGET:8080; }" > "$CONF.new"
mv "$CONF.new" "$CONF"

if ! $DC exec -T nginx nginx -t >/dev/null 2>&1; then
  echo "nginx config test failed - restoring previous config"
  mv "$CONF.bak" "$CONF"; exit 1
fi
$DC exec -T nginx nginx -s reload      # graceful: in-flight requests finish on old workers
rm -f "$CONF.bak"

CUR=$(get_active)
if [ "$CUR" != "$TARGET" ]; then echo "$CUR" > "$STATE/previous"; fi
echo "$TARGET" > "$STATE/active"
echo "Traffic now routed to: $TARGET"
