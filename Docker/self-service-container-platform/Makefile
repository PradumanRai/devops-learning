.PHONY: init up down logs test ps
init:  ; ./scripts/init-env.sh
up:    ; docker compose up -d --build
down:  ; docker compose down
ps:    ; docker compose ps
logs:  ; docker compose logs -f --tail=100
test:  ; cd backend && pip install -q -r requirements-dev.txt && python -m pytest -q
