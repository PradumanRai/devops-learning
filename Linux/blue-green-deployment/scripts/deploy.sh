#!/usr/bin/env bash
# Usage: ./scripts/deploy.sh <version>
# Builds the idle color, waits for health, smoke-tests it, switches traffic,
# verifies live traffic, and auto-rolls-back on failure.
set -euo pipefail
source "$(dirname "$0")/lib.sh"
VERSION=${1:?Usage: deploy.sh <version>}

ACTIVE=$(get_active); TARGET=$(other "$ACTIVE")
echo "Active: $ACTIVE | Deploying $VERSION to idle: $TARGET"

echo "[1/5] Building and starting $TARGET"
set_env "$(upper "$TARGET")_VERSION" "$VERSION"
$DC --profile "$TARGET" up -d --build --force-recreate "$TARGET"

echo "[2/5] Waiting for $TARGET health check"
if ! wait_healthy "$TARGET" 60; then
  echo "DEPLOY ABORTED: $TARGET never became healthy. Traffic still on $ACTIVE."
  $DC --profile "$TARGET" logs --tail 20 "$TARGET" || true
  $DC --profile "$TARGET" stop "$TARGET"
  exit 1
fi

echo "[3/5] Smoke test on $TARGET (direct, before any user traffic)"
if ! $DC exec -T nginx wget -q -O- "http://$TARGET:8080/" >/dev/null 2>&1; then
  echo "DEPLOY ABORTED: smoke test failed. Traffic still on $ACTIVE."
  $DC --profile "$TARGET" stop "$TARGET"; exit 1
fi

echo "[4/5] Switching traffic to $TARGET"
./scripts/switch.sh "$TARGET"

echo "[5/5] Verifying live traffic through nginx"
if ! verify_traffic 10; then
  echo "POST-SWITCH VERIFICATION FAILED -> rolling back"
  ./scripts/rollback.sh
  exit 1
fi
echo "SUCCESS: $VERSION is live on $TARGET. $ACTIVE kept warm for instant rollback."
