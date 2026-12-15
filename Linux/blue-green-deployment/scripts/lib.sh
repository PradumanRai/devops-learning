#!/usr/bin/env bash
# Shared helpers
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
STATE=".state"; mkdir -p "$STATE"
DC="docker compose"

get_active()   { cat "$STATE/active" 2>/dev/null || echo blue; }
get_previous() { cat "$STATE/previous" 2>/dev/null || echo ""; }
other()        { [ "$1" = "blue" ] && echo green || echo blue; }
upper()        { echo "$1" | tr '[:lower:]' '[:upper:]'; }

set_env() {  # set_env KEY VALUE  (portable, no sed -i)
  touch .env; grep -v "^$1=" .env > .env.tmp || true
  echo "$1=$2" >> .env.tmp; mv .env.tmp .env
}

container_id() { $DC --profile "$1" ps -q "$1"; }

wait_healthy() {  # wait_healthy COLOR [timeout_seconds]
  local color=$1 timeout=${2:-60} waited=0 status
  while [ $waited -lt $timeout ]; do
    status=$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "$(container_id "$color")" 2>/dev/null || echo missing)
    [ "$status" = "healthy" ] && return 0
    sleep 2; waited=$((waited+2))
  done
  echo "  last health status: $status"; return 1
}

verify_traffic() {  # verify_traffic N  -> N requests through nginx must all be 200
  local n=${1:-10} i code
  for i in $(seq 1 "$n"); do
    code=$(curl -s -o /dev/null -w '%{http_code}' http://localhost:8080/ || echo 000)
    [ "$code" = "200" ] || { echo "  request $i returned HTTP $code"; return 1; }
    sleep 0.2
  done
}
