#!/bin/bash
# Runs once inside a throwaway Elasticsearch container. Safe to re-run (idempotent).
set -euo pipefail
ES="http://elasticsearch:9200"
AUTH=(-u "elastic:${ELASTIC_PASSWORD}")
JSON=(-H "Content-Type: application/json")

echo "[setup] waiting for Elasticsearch..."
until curl -fs "${AUTH[@]}" "$ES/_cluster/health" >/dev/null; do sleep 3; done

echo "[setup] setting kibana_system password"
curl -fsS "${AUTH[@]}" "${JSON[@]}" -X POST "$ES/_security/user/kibana_system/_password" \
  -d "{\"password\":\"${KIBANA_PASSWORD}\"}" >/dev/null

echo "[setup] creating least-privilege Logstash writer role and user"
curl -fsS "${AUTH[@]}" "${JSON[@]}" -X PUT "$ES/_security/role/logstash_writer" -d '{
  "cluster": ["monitor"],
  "indices": [{"names": ["docker-logs-*"], "privileges": ["create_index", "create", "index", "write"]}]
}' >/dev/null
curl -fsS "${AUTH[@]}" "${JSON[@]}" -X PUT "$ES/_security/user/logstash_internal" -d "{
  \"password\": \"${LOGSTASH_WRITER_PASSWORD}\",
  \"roles\": [\"logstash_writer\"],
  \"full_name\": \"Logstash writer\"
}" >/dev/null

echo "[setup] ILM policy: delete indices after ${RETENTION_DAYS} days"
curl -fsS "${AUTH[@]}" "${JSON[@]}" -X PUT "$ES/_ilm/policy/docker-logs-policy" -d "{
  \"policy\": {\"phases\": {
    \"hot\": {\"actions\": {}},
    \"delete\": {\"min_age\": \"${RETENTION_DAYS}d\", \"actions\": {\"delete\": {}}}
  }}
}" >/dev/null

echo "[setup] index template docker-logs"
curl -fsS "${AUTH[@]}" "${JSON[@]}" -X PUT "$ES/_index_template/docker-logs" -d '{
  "index_patterns": ["docker-logs-*"],
  "priority": 200,
  "template": {
    "settings": {
      "number_of_shards": 1,
      "number_of_replicas": 0,
      "index.lifecycle.name": "docker-logs-policy"
    },
    "mappings": {
      "properties": {
        "@timestamp":     {"type": "date"},
        "container_name": {"type": "keyword"},
        "container_id":   {"type": "keyword"},
        "image_name":     {"type": "keyword"},
        "tag":            {"type": "keyword"},
        "service":        {"type": "keyword"},
        "env":            {"type": "keyword"},
        "stream":         {"type": "keyword"},
        "log_level":      {"type": "keyword"},
        "response":       {"type": "integer"},
        "bytes":          {"type": "long"},
        "clientip":       {"type": "keyword"},
        "verb":           {"type": "keyword"}
      }
    }
  }
}' >/dev/null

echo "[setup] done"
