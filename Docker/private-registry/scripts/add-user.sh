#!/usr/bin/env bash
# Adds a user or updates a password (bcrypt). Usage: scripts/add-user.sh <username>
set -euo pipefail
. "$(dirname "$0")/lib.sh"; init_docker
USER_NAME="${1:?Usage: $0 <username>}"
if [ -z "${REGISTRY_PASS:-}" ]; then
  read -rsp "Password for $USER_NAME: " REGISTRY_PASS; echo
  read -rsp "Confirm password: " P2; echo
  [ "$REGISTRY_PASS" = "$P2" ] || { echo "Passwords do not match." >&2; exit 1; }
fi
mkdir -p "$ROOT/auth"
FLAGS="-iB"
[ -f "$ROOT/auth/htpasswd" ] || FLAGS="-iBc"
printf '%s' "$REGISTRY_PASS" | $D run --rm -i -v "$ROOT/auth:/auth" --entrypoint htpasswd httpd:2 \
  $FLAGS /auth/htpasswd "$USER_NAME"
echo ">> User '$USER_NAME' saved. Changes apply immediately (no restart needed)."
