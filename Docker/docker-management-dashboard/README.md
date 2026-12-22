# Docker Management Dashboard

React + FastAPI dashboard for a local Docker Engine.

## Features
- List running and stopped containers.
- Start, stop and restart containers.
- View CPU and memory usage for running containers.
- Read the latest 200 lines of container logs.
- List and remove local images (Docker rejects removal of in-use images).

## Requirements
Linux host, Docker Engine, Docker Compose plugin, and port 3000 available.

## Run
```bash
cp .env.example .env
openssl rand -hex 32
nano .env
# Set DASHBOARD_API_KEY to the generated value; save the file.
docker compose up -d --build
docker compose ps
docker compose logs -f
```
Open `http://SERVER-IP:3000` on a trusted private network and enter the same API key.
Liveness check: `curl http://localhost:3000/api/health` (application process is responding).
Docker readiness check: `curl -i http://localhost:3000/api/ready` (returns 200 when the Engine responds, 503 during an outage).

## Useful commands
```bash
docker compose logs -f backend
docker compose logs -f frontend
docker compose down
docker compose up -d --build
```

## API
All endpoints except `GET /api/health` and `GET /api/ready` require `Authorization: Bearer <DASHBOARD_API_KEY>`.

- `GET /api/containers?all=true`
- `POST /api/containers/{id}/start|stop|restart`
- `GET /api/containers/{id}/stats`
- `GET /api/containers/{id}/logs?tail=200`
- `GET /api/images`
- `DELETE /api/images/{id}`

## Security warning
**Mounting `/var/run/docker.sock` grants effectively root-equivalent control of the host.** Anyone who can control this dashboard may be able to take over the machine. The deployment uses the local Unix socket and does not expose the daemon over TCP. Use only on a trusted lab VM/private network. Do not expose port 3000 directly to the public internet. Use a VPN or authenticated TLS reverse proxy for remote access. Keep `.env` secret and never commit it. The browser currently stores the API key in `localStorage`, which is readable by scripts running in that browser origin; use only on a trusted device. This is a lab tool, not a production-hardened multi-user system.

Stats are point-in-time samples, refreshed by the UI every six seconds. This dashboard manages the local Docker Engine only.
