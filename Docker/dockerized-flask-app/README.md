# Dockerized Flask App (Flask + PostgreSQL + Nginx)

A small notes API that demonstrates the core Docker skills:

| Concept | Where to look |
|---|---|
| Dockerfile (layer caching, non-root user, gunicorn) | `app/Dockerfile` |
| Docker Compose (multi-container) | `docker-compose.yml` |
| Container networking (`frontend` / `backend`) | `networks:` in compose; Nginx talks to `web`, `web` talks to `db` by service name |
| Environment variables | `.env` -> `environment:` in compose -> `os.getenv` in `app.py` |
| Persistent storage | named volume `pgdata` |

## Architecture

    Browser --> Nginx :8080 --> Flask (gunicorn) :5000 --> PostgreSQL :5432
                (frontend net)     (frontend + backend)     (backend net only)

## Run it

    cp .env.example .env        # already done in this zip; edit the password
    docker compose up --build -d
    docker compose ps

## Try it

    curl http://localhost:8080/health
    curl -X POST http://localhost:8080/notes -H "Content-Type: application/json" -d '{"content":"Learn Docker"}'
    curl http://localhost:8080/notes
    curl -X DELETE http://localhost:8080/notes/1

## Prove persistence

    docker compose down          # removes containers, KEEPS the volume
    docker compose up -d
    curl http://localhost:8080/notes     # your notes are still there

    docker compose down -v       # -v also deletes the volume (data is gone)

## Useful commands

    docker compose logs -f web           # follow app logs
    docker compose exec db psql -U notes_user -d notesdb
    docker compose exec web sh           # shell inside the Flask container
    docker network ls                    # see the frontend/backend networks
    docker volume ls                     # see pgdata
    docker compose up --build -d         # rebuild after code changes

## Ideas to extend it

- Add Redis and cache `GET /notes`
- Add a `docker-compose.override.yml` for dev with a bind mount + Flask debug
- Multi-stage Dockerfile to shrink the image
- Push the image to Docker Hub
- Add GitHub Actions to build the image on every push
