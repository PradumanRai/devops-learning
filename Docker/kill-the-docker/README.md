# Kill the Docker (full-stack MVP)
React-free static frontend (Nginx) + FastAPI + PostgreSQL, all in Docker Compose.
The Docker terminal simulator runs in the browser; the backend stores accounts, saved progress and the leaderboard.

## Run on Ubuntu
    sudo apt update && sudo apt install -y ca-certificates curl
    curl -fsSL https://get.docker.com | sudo sh        # installs Docker Engine + Compose plugin
    sudo usermod -aG docker $USER && newgrp docker
    unzip kill-the-docker.zip && cd kill-the-docker
    cp .env.example .env && nano .env                  # set a strong POSTGRES_PASSWORD
    docker compose up -d --build
    curl localhost:8080/api/health                     # {"status":"ok"}
Open http://SERVER_IP:8080. Click "Log in" (first login creates the account).

## Build and push images (for later deployment)
    docker login
    docker build -t YOURUSER/ktd-backend:1.0.0 backend
    docker build -t YOURUSER/ktd-frontend:1.0.0 frontend
    docker push YOURUSER/ktd-backend:1.0.0 && docker push YOURUSER/ktd-frontend:1.0.0
On the target server, replace each `build:` in docker-compose.yml with `image: YOURUSER/ktd-...:1.0.0`, then `docker compose up -d`.

## Useful
    docker compose logs -f backend      docker compose down      docker compose down -v   # also deletes data
API docs (when published): add a port mapping for backend:8000 and open /docs.

## Known limits
- XP/progress is computed in the browser and saved to the server, so it is NOT cheat-proof (server-authoritative scoring is the next step).
- No Alembic migrations (tables auto-created), no HTTPS (put Nginx/Caddy + Let's Encrypt or an AWS ALB in front), no admin UI, no automated tests.
- Levels 4-12 are not built.

## Deploy only the game on Vercel (no backend)
Upload just the `frontend` folder (it contains `index.html`) with Vercel Drop, or push it to GitHub and connect the repo.
The Log in button is hidden in this version; progress saves in the browser only. All 12 levels are included.
