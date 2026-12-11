# Docker Container Monitoring System

Prometheus + Grafana + cAdvisor + Node Exporter, with a demo workload and a ready-made dashboard.

| Service | Role | URL |
|---|---|---|
| Grafana | Dashboards | http://localhost:3000 (login: see `.env`, default `admin` / `change_me_please`) |
| Prometheus | Scrapes, stores and queries metrics, evaluates alerts | http://localhost:9090 |
| cAdvisor | Per-container metrics | http://localhost:8080 |
| Node Exporter | Host machine metrics | http://localhost:9100/metrics |
| demo-web | Sample nginx to monitor | http://localhost:8081 |
| load-generator | Sends requests to demo-web so graphs move | (no port) |

## How it fits together

    cAdvisor ─────┐  /metrics  (container CPU, memory, network, disk)
    Node Exporter ┤  /metrics  (host CPU, memory, disk, network)
    Prometheus ───┘  <── scrapes every 15s (PULL model), stores time series, runs alert rules
         ▲
         │ PromQL queries
      Grafana ── provisioned datasource + dashboard (no manual setup)

All services share the `monitoring` network and find each other by service name
(`prometheus:9090`, `cadvisor:8080`, `node-exporter:9100`).

## Run

    docker compose up -d
    docker compose ps

1. Open **http://localhost:9090/targets** — all three targets should be **UP**.
2. Open **http://localhost:3000** → Dashboards → **Docker Container Monitoring**.
   Wait ~1 minute for graphs to fill in.

## Try it

**Generate a CPU spike and trigger an alert**

    docker compose --profile stress up -d cpu-burner

Watch `cpu-burner` climb in the "Container CPU usage" panel. After about a minute the
`HighContainerCPU` alert goes from *Pending* to *Firing* at http://localhost:9090/alerts.

    docker compose stop cpu-burner       # alert resolves

**Simulate an outage**

    docker compose stop cadvisor         # TargetDown fires after 30s
    docker compose start cadvisor

**Run PromQL in the Prometheus UI** (Graph tab)

    # CPU per container, as % of one core
    sum by (name) (rate(container_cpu_usage_seconds_total{name!=""}[1m])) * 100

    # Memory per container
    container_memory_working_set_bytes{name!=""}

    # Network received per container (bytes/sec)
    sum by (name) (rate(container_network_receive_bytes_total{name!=""}[1m]))

    # Host memory used (%)
    (1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes) * 100

    # Top 3 containers by memory
    topk(3, container_memory_working_set_bytes{name!=""})

## Concepts you're practicing

- **Metrics**: numbers sampled over time. `container_cpu_usage_seconds_total` is a *counter*
  (only goes up), so you wrap it in `rate()`. `container_memory_working_set_bytes` is a *gauge*
  (goes up and down) and is used directly.
- **Exporters**: small programs that expose another system's stats at `/metrics`
  (cAdvisor for containers, Node Exporter for the host).
- **Pull model**: Prometheus fetches from targets; targets don't push. Config: `prometheus/prometheus.yml`.
- **Alerting rules**: `prometheus/rules/alerts.yml` (expression + `for:` duration + labels/annotations).
- **Provisioning**: Grafana's datasource and dashboard are loaded from files in `grafana/provisioning/`
  and `grafana/dashboards/`, so the setup is reproducible.
- **Persistence**: named volumes `prometheus_data` and `grafana_data` keep metrics and Grafana settings across restarts.

## Troubleshooting

- **Docker Desktop on macOS/Windows**: cAdvisor and Node Exporter see the *Linux VM* Docker runs in,
  not your laptop. Container metrics still work; host numbers describe the VM. If Node Exporter fails to
  start because of `rslave`, change its volume to `/:/host:ro`.
- **cAdvisor shows no `name` labels / empty container panels**: on some setups (rootless Docker,
  some WSL2 configs) cAdvisor can't map cgroups to names. Check http://localhost:8080/containers/.
- **A port is already in use**: change it in `.env`, then `docker compose up -d`.
- **Target DOWN**: `docker compose logs cadvisor` (or the failing service).

## Clean up

    docker compose --profile stress down        # stops everything, keeps data
    docker compose --profile stress down -v     # also deletes the metrics and Grafana volumes

## Ideas to extend it

- Add **Alertmanager** and send alerts to Slack or email
- Add **Loki + Promtail** for logs, so you cover metrics and logs
- Export metrics from your own app (`prometheus_client` in Python) and scrape it
- Add Postgres/Redis/Nginx exporters and monitor project 3's stack
- Put Grafana behind the Nginx reverse proxy from project 2
