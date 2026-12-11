# Multi-Container App: React + FastAPI + PostgreSQL + Redis

A task manager where every layer runs in its own container.

| Service | Tech | Port on your machine |
|---|---|---|
| frontend | React (Vite) served by Nginx | http://localhost:3000 |
| api | FastAPI + Uvicorn | http://localhost:8000 (docs at /docs) |
| db | PostgreSQL 16 | not published (private) |
| redis | Redis 7 | not published (private) |

    Browser ──> frontend :3000   (static React build)
        │
        └─────> api :8000 ──┬──> redis :6379     (cache + visit counter)
                            └──> db    :5432     (tasks table)

## Run

    docker compose up --build -d
    docker compose ps          # wait until api/db/redis show "healthy"

Open http://localhost:3000 and add some tasks. Change ports in `.env` if needed.

## How the Docker concepts show up

**Service discovery.** The API connects to `db` and `redis` by name (`POSTGRES_HOST=db`,
`REDIS_HOST=redis`). Docker's internal DNS resolves service names to container IPs, so no IP
addresses appear anywhere. Prove it:

    docker compose exec api python -c "import socket; print(socket.gethostbyname('db'), socket.gethostbyname('redis'))"

**Networks.** `frontend` connects the web container and API; `backend` connects the API, db and
Redis. The frontend container cannot reach the database, and neither database is published to your host.

**Volumes.** `pgdata` holds PostgreSQL files, `redisdata` holds Redis' append-only file.
Data survives container removal:

    docker compose down            # containers gone, volumes kept
    docker compose up -d
    # your tasks and the visit counter are still there

    docker compose down -v         # -v deletes the volumes -> data is gone
    docker volume ls

**Healthchecks + depends_on.** Compose starts db and redis first, waits until they are healthy,
then starts the API, then the frontend.

## Watch the cache work (cache-aside pattern)

The badge in the UI shows where the list came from. Or with curl:

    curl -s localhost:8000/api/tasks | head -c 120    # "source":"database"  (first call)
    curl -s localhost:8000/api/tasks | head -c 120    # "source":"cache"     (within 30s)

Adding, toggling or deleting a task deletes the cache key, so the next read hits the database again.

Peek inside Redis and Postgres:

    docker compose exec redis redis-cli keys '*'
    docker compose exec redis redis-cli ttl tasks:all
    docker compose exec db psql -U app_user -d appdb -c "SELECT * FROM tasks;"

## Other useful commands

    docker compose logs -f api
    curl localhost:8000/health
    docker compose up --build -d api       # rebuild only the backend after code changes
    docker compose exec api sh

## Notes

- The React app calls the API from your browser, so `VITE_API_URL` is baked in at build time
  (build arg in `docker-compose.yml`). If you change `BACKEND_PORT`, rebuild: `docker compose up --build -d`.
- CORS on the API only allows `http://localhost:${FRONTEND_PORT}`.
- Change the Postgres password in `.env` before using this for anything real.

## Ideas to extend it

- Add a Redis-backed rate limiter to the API
- Add a `docker-compose.dev.yml` with bind mounts and hot reload (`uvicorn --reload`, `vite dev`)
- Add Alembic migrations instead of `CREATE TABLE IF NOT EXISTS`
- Put Nginx in front of both services (project 2) so everything is on one domain
- Swap React for Next.js
