#!/usr/bin/env bash
# Starts ELK, waits until healthy, configures Kibana, then starts the demo apps.
set -euo pipefail
. "$(dirname "$0")/lib.sh"; cd "$ROOT"

echo ">> Starting ELK stack (first start pulls ~2 GB of images)..."
$COMPOSE -f docker-compose.yml up -d
echo ">> Waiting for Kibana to become healthy (1-3 minutes)..."
for i in $(seq 1 80); do
  state=$($D inspect -f '{{.State.Health.Status}}' elk-kibana 2>/dev/null || echo starting)
  [ "$state" = "healthy" ] && break
  sleep 5
done
[ "$state" = "healthy" ] || { echo "Kibana not healthy yet. Check: $COMPOSE logs kibana setup"; exit 1; }

./scripts/kibana-setup.sh

echo ">> Starting demo applications (logging through the gelf driver)..."
$COMPOSE -f docker-compose.apps.yml up -d
HOST=$(hostname -I | awk '{print $1}')
echo
echo "Kibana:   http://${HOST:-localhost}:5601   user: elastic   password: $ELASTIC_PASSWORD"
echo "Demo web: http://${HOST:-localhost}:8081"
echo "Logs appear in Kibana > Discover within ~15 seconds. Run ./scripts/health.sh to verify the pipeline."
