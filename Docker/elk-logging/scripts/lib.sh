#!/usr/bin/env bash
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
[ -f "$ROOT/.env" ] || { echo "Missing .env. Run scripts/setup-host.sh first." >&2; exit 1; }
set -a; . "$ROOT/.env"; set +a
D="docker"; docker info >/dev/null 2>&1 || D="sudo docker"
COMPOSE="$D compose"
ES_URL="http://localhost:9200"
KB_URL="http://localhost:5601"
