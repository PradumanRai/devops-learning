#!/usr/bin/env bash
# Usage: ./scripts/scan.sh <image> [severity-threshold]
# Exit code 1 if vulnerabilities at/above threshold are found (CI gate).
set -euo pipefail

IMAGE="${1:?Usage: scan.sh <image> [SEVERITY]}"
SEVERITY="${2:-HIGH,CRITICAL}"
OUT="reports"; mkdir -p "$OUT"
NAME="$(echo "$IMAGE" | tr '/:' '__')"

command -v trivy >/dev/null || { echo "Install Trivy: https://trivy.dev"; exit 2; }

echo "==> Scanning vulnerabilities in $IMAGE"
trivy image --scanners vuln,secret,misconfig --format json \
  --output "$OUT/$NAME.json" "$IMAGE"

echo "==> Table summary"
trivy image --severity "$SEVERITY" --ignore-unfixed "$IMAGE"

echo "==> Generating HTML report"
python3 scripts/report.py "$OUT/$NAME.json" "$OUT/$NAME.html"

echo "==> Checking non-root user"
USER_CFG="$(docker inspect --format '{{.Config.User}}' "$IMAGE")"
if [[ -z "$USER_CFG" || "$USER_CFG" == "root" || "$USER_CFG" == "0" ]]; then
  echo "FAIL: image runs as root"; ROOT_FAIL=1
else
  echo "PASS: image runs as user '$USER_CFG'"; ROOT_FAIL=0
fi

echo "==> Gate: failing on $SEVERITY"
trivy image --exit-code 1 --severity "$SEVERITY" --ignore-unfixed --quiet "$IMAGE" || GATE=1
exit $(( ${GATE:-0} | ROOT_FAIL ))
