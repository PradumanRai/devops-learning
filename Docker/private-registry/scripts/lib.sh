#!/usr/bin/env bash
# Shared helpers; source this from other scripts.
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [ -f "$ROOT/.env" ]; then set -a; . "$ROOT/.env"; set +a; fi
REGISTRY_HOST="${REGISTRY_HOST:-localhost}"
REGISTRY_PORT="${REGISTRY_PORT:-5000}"
REGISTRY="$REGISTRY_HOST:$REGISTRY_PORT"
CA="$ROOT/certs/ca.crt"

init_docker() {
  D="docker"
  if ! docker info >/dev/null 2>&1; then D="sudo docker"; fi
  if $D compose version >/dev/null 2>&1; then
    COMPOSE="$D compose"
  elif command -v docker-compose >/dev/null 2>&1; then
    if [ "$D" = "docker" ]; then COMPOSE="docker-compose"; else COMPOSE="sudo docker-compose"; fi
  else
    echo "ERROR: docker compose not found. Run scripts/install-docker.sh" >&2; exit 1
  fi
}

# Reads credentials from REGISTRY_USER / REGISTRY_PASS or prompts.
get_creds() {
  if [ -z "${REGISTRY_USER:-}" ]; then read -rp "Registry username: " REGISTRY_USER; fi
  if [ -z "${REGISTRY_PASS:-}" ]; then read -rsp "Registry password: " REGISTRY_PASS; echo; fi
}
