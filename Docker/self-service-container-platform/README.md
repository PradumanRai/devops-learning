# self-service-container-platform

A developer portal for deploying, monitoring and managing Docker applications **without typing Docker commands**.
Pick a template (or bring your own image), click deploy, then watch live logs and CPU / memory - with role-based access, a full audit trail, and Prometheus + Grafana underneath.

![Dashboard](docs/screenshots/07-dashboard.png)

| Live logs | Metrics |
|---|---|
| ![Logs](docs/screenshots/04-logs.png) | ![Metrics](docs/screenshots/05-metrics.png) |

## Stack

| Layer | Tech |
|---|---|
| Frontend | Next.js 14 (App Router, TypeScript), three.js 3D scenes, CSS-3D tilt cards |
| API | Python FastAPI, SQLAlchemy 2, JWT auth, WebSockets for live logs |
| Containers | Docker Engine API (docker SDK) via the host's Docker socket |
| Data | PostgreSQL (users, deployments, history) · Redis (stats history, login rate-limit) |
| Edge | Nginx reverse proxy (UI + API + WebSocket upgrade) |
| Observability | Prometheus scrapes the API; Grafana dashboard is provisioned automatically |

## Features (the 7 modules)

1. **Authentication + RBAC** - JWT login, self-registration, admin user management (role + enable/disable).
2. **Deployment dashboard** - fleet summary, status filters, per-app cards, 3D status cube on each app.
3. **Start / stop / restart / delete** - from the dashboard or the app page.
4. **Live container logs** - streamed over WebSocket, with pause / follow / clear and auto-reconnect.
5. **CPU & memory monitoring** - live gauges + charts (history kept in Redis), long-term in Grafana.
6. **Application templates** - Nginx, Whoami, Uptime Kuma, Adminer, Redis, PostgreSQL, Apache, Node-RED; admins can add/remove templates.
7. **Deployment history** - every deploy/start/stop/restart/delete with who, when and result. History survives deleting the app.

### Roles

| | admin | developer | viewer |
|---|:-:|:-:|:-:|
| See deployments | all | own | all (read-only) |
| Deploy / start / stop / restart / delete | all | own | - |
| View logs, metrics, history | all | own | all |
| Manage templates and users | ✓ | - | - |

Other people's deployments return `404` (not `403`), so IDs don't leak. New sign-ups get `DEFAULT_ROLE` (developer).

## Quick start

Requirements: Docker Engine 24+ with the Compose plugin.

```bash
./scripts/init-env.sh        # writes .env with random secrets and prints the admin login
docker compose up -d --build
```

Then open **http://\<host\>:8480** and sign in as `admin` with the password printed by the script.

### Ports

Chosen to stay clear of 3000 / 8000 / 8080 / 8082. Change any of them in `.env`.

| What | Host port | Variable |
|---|---|---|
| App (UI + API via Nginx) | **8480** | `HTTP_PORT` |
| Grafana | **3480** | `GRAFANA_PORT` |
| Prometheus | **9490** | `PROMETHEUS_PORT` |
| Apps users deploy | **20000-20100** | `APP_PORT_START` / `APP_PORT_END` |

Postgres, Redis, the API and the frontend are **not** published - they live on the internal Compose network.
Free host ports are picked automatically; ports already used by *any* container on the host are skipped.
Set `PUBLIC_HOST` to your server's IP/DNS so the "Open app" links work from other machines.

Grafana: `http://<host>:3480` -> user `admin`, password = `GRAFANA_PASSWORD` -> dashboard **Container Platform - Overview**.

## Architecture

```
Browser ──► Nginx :8480 ──┬─ /      ─► Next.js (frontend)
                          └─ /api/  ─► FastAPI ──┬─► PostgreSQL
                              (WS logs)          ├─► Redis (stats history, rate limit)
                                                 └─► Docker Engine (/var/run/docker.sock)
                                                        └─ scp-<name> containers  (network: scp-apps, labels: scp.*)
Prometheus ──scrapes──► api:8000/metrics ──► Grafana
```

* The API creates containers named `scp-<name>`, labelled `scp.managed=true`, on a dedicated `scp-apps` network, with memory/CPU limits, `no-new-privileges` and `restart: unless-stopped`.
* A background sampler (every 5 s) reads container stats, writes history to Redis and updates Prometheus gauges.
* If Redis is down the API falls back to in-memory history/rate-limits instead of failing.
* `/api/metrics` is blocked at Nginx; Prometheus reaches `/metrics` on the internal network only.

## API

Interactive docs are served by FastAPI at `/docs` inside the API container (not published by default).

| Method | Path | Notes |
|---|---|---|
| POST | `/auth/register`, `/auth/login` | login is rate-limited (Redis) |
| GET | `/auth/me` | |
| GET/PATCH | `/users`, `/users/{id}` | admin |
| GET/POST/DELETE | `/templates`, `/templates/{slug}` | write = admin |
| GET/POST | `/deployments` | POST returns `202`; deploy runs in the background |
| GET/DELETE | `/deployments/{id}` | |
| POST | `/deployments/{id}/start\|stop\|restart` | |
| GET | `/deployments/{id}/logs`, `/stats`, `/history` | |
| WS | `/ws/deployments/{id}/logs?token=` | live log stream |
| GET | `/history`, `/overview`, `/health`, `/metrics` | |

## Development

```bash
# backend tests (no Docker needed - a fake Docker service is injected)
cd backend && pip install -r requirements-dev.txt && python -m pytest -q

# frontend (expects the API on :8000; override with DEV_API_URL)
cd frontend && npm install && npm run dev
```

## Security notes - read before exposing this

* **The Docker socket is root on the host.** Anyone who can compromise the API can control Docker. Run this on a lab/internal host, or put a filtering proxy such as `tecnativa/docker-socket-proxy` in front of the socket.
* Put TLS in front (Nginx + certificates, or a cloud load balancer) before using it beyond a trusted network, and set `ALLOW_REGISTRATION=false` once your users exist.
* Secrets come from `.env` (never committed). `init-env.sh` generates strong random values.
* Developers may deploy arbitrary images. Resource caps (`max 2 GB / 2 CPUs`, 10 apps per developer) are enforced server-side; tighten them in `backend/app/config.py` or restrict custom images if needed.
* Tables are created automatically at start-up (`create_all`). For schema changes in production, add Alembic migrations.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `bind: address already in use` | Change `HTTP_PORT`, `GRAFANA_PORT` or `PROMETHEUS_PORT` in `.env`, then `docker compose up -d` |
| Header says "Docker engine unreachable" | The API can't read `/var/run/docker.sock` - check the mount and the socket's permissions |
| Deployment `failed: pull access denied` | Wrong image name, or a private registry (run `docker login` on the host) |
| "No free host ports left" | Widen `APP_PORT_START` / `APP_PORT_END` or delete unused apps |
| Logs tab says "container not running" | Start the app; logs stream only while it runs |
| `docker compose logs -f api` | API start-up and sampler errors |
