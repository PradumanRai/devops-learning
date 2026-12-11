#!/usr/bin/env bash
# Removes a user. Usage: scripts/remove-user.sh <username>
set -euo pipefail
. "$(dirname "$0")/lib.sh"; init_docker
USER_NAME="${1:?Usage: $0 <username>}"
$D run --rm -v "$ROOT/auth:/auth" --entrypoint htpasswd httpd:2 -D /auth/htpasswd "$USER_NAME"
