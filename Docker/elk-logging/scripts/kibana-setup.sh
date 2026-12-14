#!/usr/bin/env bash
# Creates the "Docker Logs" data view and a few saved searches in Kibana via its API.
set -euo pipefail
. "$(dirname "$0")/lib.sh"
python3 - "$KB_URL" "elastic" "$ELASTIC_PASSWORD" <<'PY'
import sys, json, base64, urllib.request, urllib.error
base, user, pw = sys.argv[1:4]
hdr = {"kbn-xsrf": "true", "Content-Type": "application/json",
       "Authorization": "Basic " + base64.b64encode(f"{user}:{pw}".encode()).decode()}

def call(method, path, body):
    req = urllib.request.Request(base + path, json.dumps(body).encode(), hdr, method=method)
    try:
        urllib.request.urlopen(req, timeout=30).read()
        return True
    except urllib.error.HTTPError as e:
        print(f"  ! {path}: HTTP {e.code} {e.read().decode()[:200]}")
        return False

print(">> Creating data view 'Docker Logs' (docker-logs-*)")
call("POST", "/api/data_views/data_view", {"override": True, "data_view": {
    "id": "docker-logs", "title": "docker-logs-*", "name": "Docker Logs", "timeFieldName": "@timestamp"}})

searches = [
    ("errors", "Errors - all containers", "log_level:ERROR",
     ["container_name", "log_level", "message"]),
    ("warnings-errors", "Warnings and errors", "log_level:(ERROR or WARN)",
     ["container_name", "log_level", "message"]),
    ("nginx-5xx", "nginx 5xx responses", "response >= 500",
     ["clientip", "verb", "request", "response"]),
    ("api-slow", "API requests slower than 1s", "app.service:api and app.latency_ms > 1000",
     ["app.path", "app.status", "app.latency_ms", "app.error"]),
    ("worker-failures", "Worker failed jobs", "app.service:worker and app.event:job_failed",
     ["app.job_id", "app.traceback"]),
]
for sid, title, query, cols in searches:
    src = {"query": {"query": query, "language": "kuery"}, "filter": [],
           "indexRefName": "kibanaSavedObjectMeta.searchSourceJSON.index"}
    ok = call("POST", f"/api/saved_objects/search/{sid}?overwrite=true", {
        "attributes": {"title": title, "description": "", "columns": cols,
                       "sort": [["@timestamp", "desc"]], "grid": {}, "hideChart": False,
                       "kibanaSavedObjectMeta": {"searchSourceJSON": json.dumps(src)}},
        "references": [{"id": "docker-logs", "name": "kibanaSavedObjectMeta.searchSourceJSON.index",
                        "type": "index-pattern"}]})
    print(f"  {'+' if ok else '-'} saved search: {title}")
PY
