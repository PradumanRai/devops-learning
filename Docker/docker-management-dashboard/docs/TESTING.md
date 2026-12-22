# Quick test checklist

## Mocked backend tests

From `Docker/docker-management-dashboard/backend`, install the development requirements and run the backend suite:

```bash
python -m pip install -r requirements-dev.txt
python -m pytest
```

These tests use mocked Docker clients and do not contact or modify the host Docker Engine.

1. `docker compose up -d --build`
2. `docker compose ps` — both dashboard services should be running.
3. `curl http://localhost:3000/api/health` — expect application liveness (`{"status":"ok"}`).
4. `curl -i http://localhost:3000/api/ready` — expect 200 when Docker is reachable and 503 during a Docker outage.
5. Open the dashboard and enter the configured API key.
6. Confirm containers, CPU/memory values, logs and images are displayed.
7. Start/stop a disposable test container.
8. Try an incorrect API key with `curl -i -H 'Authorization: Bearer wrong' http://localhost:3000/api/containers` — expect 401.
9. Remove only an unused disposable image.

Do not run destructive tests against important containers or images.
