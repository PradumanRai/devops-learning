# Centralized Docker Logging with ELK

Collects logs from many containers into one searchable place, using Docker's built-in
**GELF logging driver**, **Logstash**, **Elasticsearch** and **Kibana**.

```
 demo containers            Docker daemon              ELK stack (docker compose)
 ┌────────────┐  stdout/   ┌──────────────┐  UDP    ┌──────────┐      ┌───────────────┐    ┌────────┐
 │ web (nginx)│  stderr    │ gelf logging │  12201  │ Logstash │ ───► │ Elasticsearch │ ◄─ │ Kibana │
 │ api        │ ─────────► │ driver       │ ──────► │ parse &  │      │ daily indices │    │ :5601  │
 │ worker     │            │              │         │ enrich   │      │ + 7-day ILM   │    └────────┘
 │ loadgen    │            └──────────────┘         └──────────┘      └───────────────┘
 └────────────┘
```

No agents or sidecars: each container's `logging:` block in `docker-compose.apps.yml` sends its
output straight to Logstash.

## Requirements
Ubuntu VM with about 4 GB RAM, 10 GB free disk, internet access to pull images.

## Quick start
```bash
unzip docker-elk-logging.zip && cd docker-elk-logging
chmod +x scripts/*.sh setup/setup.sh
./scripts/setup-host.sh      # Docker, vm.max_map_count, .env with random passwords
newgrp docker                # only if Docker was just installed
./scripts/start.sh           # ELK + Kibana config + demo apps
./scripts/health.sh          # verifies every hop of the pipeline
```
Open `http://<vm-ip>:5601` and log in as `elastic` with the `ELASTIC_PASSWORD` from `.env`.
Then go to **Discover**, choose the **Docker Logs** data view, and you should see logs within seconds.
Open TCP 5601 in your firewall/security group if you browse from another machine.

## What is in the stack
| Piece | Role |
|---|---|
| `docker-compose.yml` | Elasticsearch, Logstash, Kibana, plus a one-shot `setup` job |
| `docker-compose.apps.yml` | Demo containers using `driver: gelf` |
| `logstash/pipeline/docker-logs.conf` | GELF input, parsing (JSON and nginx access logs), severity normalisation, output |
| `setup/setup.sh` | Sets passwords, creates a least-privilege Logstash user, ILM retention policy, index template |
| `scripts/` | `start`, `stop`, `health`, `query`, `kibana-setup` |

Fields you can search: `container_name`, `service`, `env`, `stream` (stdout/stderr),
`log_level` (INFO/WARN/ERROR, normalised across containers), `message`, plus parsed
`app.*` fields from JSON logs and `clientip`, `verb`, `request`, `response`, `bytes` from nginx.

## Log analysis exercises (type these in Discover's KQL bar)
```
log_level:ERROR                                  all errors from every container
container_name:demo-api and log_level:ERROR      errors from one service
response >= 500                                  nginx server errors
app.latency_ms > 1000                            slow API calls
app.event:job_failed                             worker failures (traceback in app.traceback)
stream:stderr and not log_level:ERROR            stderr noise that is not an error
```
Saved searches for several of these were created for you (Discover > Open).

**Build a dashboard:** Dashboard > Create > Create visualization (Lens), data view *Docker Logs*:
1. Bar chart: `@timestamp` on X, count on Y, break down by `log_level`.
2. Donut: top values of `container_name`.
3. Table: top `response` values for nginx traffic.
4. Metric: count with filter `log_level:ERROR`.
Save as "Container Health".

**From the terminal:** `./scripts/query.sh counts | levels | errors | status`

## Using it with your own containers
Add this to any service in a compose file:
```yaml
    labels: { service: myapp, env: prod }
    logging:
      driver: gelf
      options:
        gelf-address: "udp://127.0.0.1:12201"
        tag: "{{.Name}}"
        labels: "service,env"
```
or for a single container: `docker run --log-driver gelf --log-opt gelf-address=udp://127.0.0.1:12201 nginx`.

To apply it to **every** new container on the host, put `scripts/enable-gelf-default.example.json`
into `/etc/docker/daemon.json` and restart Docker. Existing containers must be recreated to pick it
up. The ELK containers set `json-file` explicitly so they never log into themselves.
Applications on other hosts: point `gelf-address` at this VM's IP and open UDP 12201 (to those hosts only).

Plain `docker logs <name>` still works with Docker 20.10 and later, because the daemon keeps a local copy.

## Troubleshooting guide
Run `./scripts/health.sh` first. It checks the host, containers, Elasticsearch, Logstash event
counters, and sends a test message through the whole path.

| Symptom | Likely cause and fix |
|---|---|
| Elasticsearch restarts, log says `max virtual memory areas vm.max_map_count [65530] is too low` | `sudo sysctl -w vm.max_map_count=262144` (setup-host.sh persists it) |
| Containers killed or stuck at start | Not enough RAM. Lower `ES_HEAP` and `LS_HEAP` in `.env`, then `docker compose up -d` |
| `setup` exits with an error | `docker compose logs setup`. Usually Elasticsearch was not ready; rerun `./scripts/start.sh` |
| Kibana loads but Discover is empty | Time picker range too short, or no logs arrived. Check `health.sh` step 4: if events `in` is 0, the driver is not reaching Logstash |
| Events `in` is 0 | Container not created with the gelf driver (`docker inspect -f '{{.HostConfig.LogConfig}}' demo-api`), Logstash not running, or UDP 12201 blocked |
| Events `in` grows, `out` does not | Logstash cannot write: `docker compose logs logstash`. Look for 401/403 (password mismatch in `.env`) or mapping errors |
| Cluster status `yellow` | Replicas cannot be allocated on a single node; this project sets replicas to 0 to avoid it |
| Cluster `red` or writes rejected, `flood stage disk watermark` | Disk is above 95%. Free space, lower `RETENTION_DAYS`, or `./scripts/stop.sh --purge` |
| Fields look wrong, `_grokparsefailure` / `_access_grok_failure` tags | Log format differs from the pattern. Uncomment the `stdout { rubydebug }` output in the pipeline and `docker compose restart logstash` |
| Java stack trace shows up as many separate events | The GELF driver sends one event per line. Log tracebacks as one JSON field (see `apps/worker.py`) or use Logstash multiline handling |
| Changed `.env` passwords after first start | Rerun `docker compose up -d` so the `setup` job applies them |
| `docker logs` is empty | Docker older than 20.10 does not keep a local copy with the gelf driver; upgrade Docker |

Useful commands:
```bash
docker compose logs -f logstash                 # pipeline errors
curl -s localhost:9600/_node/stats/pipelines?pretty | head -50
curl -u elastic:$ELASTIC_PASSWORD localhost:9200/_cat/indices/docker-logs-*?v
curl -u elastic:$ELASTIC_PASSWORD localhost:9200/_cluster/allocation/explain?pretty
```

## Retention and storage
Logs go to one index per day (`docker-logs-YYYY.MM.dd`). The ILM policy `docker-logs-policy` deletes
indices after `RETENTION_DAYS` (default 7). Data is stored in the `esdata` Docker volume;
`./scripts/stop.sh --purge` deletes it.

## Security notes
- Elasticsearch security is enabled; passwords are random and stored in `.env` (not committed).
- Elasticsearch (9200) and the Logstash API (9600) are bound to `127.0.0.1` only. Kibana is on 5601.
- Logstash writes with a restricted `logstash_internal` user limited to `docker-logs-*`.
- HTTP between ELK containers is plain, inside the private Docker network. For production add TLS.
- GELF over UDP is unauthenticated and unencrypted: restrict UDP 12201 with a firewall.

## Ideas to extend it
- Alerting: Kibana Rules for "more than 10 errors in 5 minutes" with email/Slack connector
- Add Filebeat to collect host files (`/var/log/syslog`, `auth.log`)
- Add a second Logstash pipeline or Kafka buffer for reliability under load
- Multi-node Elasticsearch with replicas, snapshots to object storage
