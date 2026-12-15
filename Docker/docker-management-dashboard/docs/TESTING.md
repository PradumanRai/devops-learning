# Quick test checklist

1. `docker compose up -d --build`
2. `docker compose ps` — both dashboard services should be running.
3. `curl http://localhost:3000/api/health` — expect Docker connected.
4. Open the dashboard and enter the configured API key.
5. Confirm containers, CPU/memory values, logs and images are displayed.
6. Start/stop a disposable test container.
7. Try an incorrect API key with `curl -i -H 'Authorization: Bearer wrong' http://localhost:3000/api/containers` — expect 401.
8. Remove only an unused disposable image.

Do not run destructive tests against important containers or images.
