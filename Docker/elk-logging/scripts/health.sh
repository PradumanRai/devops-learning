#!/usr/bin/env bash
# Troubleshooting helper: checks each hop of the pipeline and sends a test log end-to-end.
set -uo pipefail
. "$(dirname "$0")/lib.sh"; cd "$ROOT"
es() { curl -fsS -u "elastic:$ELASTIC_PASSWORD" "$ES_URL/$1"; }
ok()  { echo "  [ OK ] $*"; }
bad() { echo "  [FAIL] $*"; }

echo "1. Host"
[ "$(sysctl -n vm.max_map_count)" -ge 262144 ] && ok "vm.max_map_count" || bad "vm.max_map_count < 262144 (Elasticsearch will crash)"
echo "2. Containers"
$COMPOSE -f docker-compose.yml ps --format 'table {{.Name}}\t{{.Status}}' 2>/dev/null | sed 's/^/  /'
echo "3. Elasticsearch"
es "_cluster/health" >/tmp/h.json 2>/dev/null && ok "cluster: $(python3 -c 'import json; print(json.load(open("/tmp/h.json"))["status"])')" || bad "cannot reach Elasticsearch on $ES_URL"
es "_cat/indices/docker-logs-*?h=index,docs.count,store.size&s=index" 2>/dev/null | sed 's/^/  /'
es "_cat/allocation?h=disk.percent,disk.used,disk.avail" 2>/dev/null | sed 's/^/  disk: /'
echo "4. Logstash"
curl -fsS localhost:9600/_node/stats/events 2>/dev/null | python3 -c '
import sys, json
e = json.load(sys.stdin)["events"]
print("  events in=%s filtered=%s out=%s" % (e["in"], e["filtered"], e["out"]))' || bad "Logstash API not answering on :9600"
echo "5. End-to-end test (GELF UDP -> Logstash -> Elasticsearch)"
MARK="healthcheck-$(date +%s)"
printf '{"version":"1.1","host":"health.sh","short_message":"%s","level":6,"_service":"healthcheck","_container_name":"health-test"}' "$MARK" > /dev/udp/127.0.0.1/12201
for i in 1 2 3 4 5 6 7 8; do
  sleep 2
  n=$(es "docker-logs-*/_count?q=message:%22$MARK%22" 2>/dev/null | python3 -c 'import sys,json;print(json.load(sys.stdin)["count"])' 2>/dev/null || echo 0)
  [ "${n:-0}" -ge 1 ] && { ok "test message arrived in Elasticsearch"; exit 0; }
done
bad "test message did not arrive. Check: $COMPOSE logs logstash | tail -50"
exit 1
