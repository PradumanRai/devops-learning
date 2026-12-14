#!/usr/bin/env bash
# Quick log analysis from the terminal.
#   scripts/query.sh counts     log volume per container, last 15 minutes
#   scripts/query.sh levels     count by log_level, last 15 minutes
#   scripts/query.sh errors     latest 10 error events
#   scripts/query.sh status     nginx responses by HTTP status, last 15 minutes
set -euo pipefail
. "$(dirname "$0")/lib.sh"
q() { curl -fsS -u "elastic:$ELASTIC_PASSWORD" -H 'Content-Type: application/json' "$ES_URL/docker-logs-*/_search" -d "$1"; }
RANGE='{"range":{"@timestamp":{"gte":"now-15m"}}}'
agg() { q "{\"size\":0,\"query\":$RANGE,\"aggs\":{\"a\":{\"terms\":{\"field\":\"$1\",\"size\":20}}}}" | python3 -c '
import sys, json
for b in json.load(sys.stdin)["aggregations"]["a"]["buckets"]:
    print("  %-20s %s" % (b["key"], b["doc_count"]))'; }
case "${1:-counts}" in
  counts) agg container_name ;;
  levels) agg log_level ;;
  status) agg response ;;
  errors) q "{\"size\":10,\"sort\":[{\"@timestamp\":\"desc\"}],\"query\":{\"term\":{\"log_level\":\"ERROR\"}}}" |
    python3 -c '
import sys,json
for h in json.load(sys.stdin)["hits"]["hits"]:
    s=h["_source"]; print(s["@timestamp"], s.get("container_name","?"), s.get("message","")[:140])' ;;
  *) sed -n 2,6p "$0" ;;
esac
