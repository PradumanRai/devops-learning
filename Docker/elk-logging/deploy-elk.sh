#!/usr/bin/env bash
set -Eeuo pipefail

PROJECT="$HOME/docker-elk-logging"
REPO="$HOME/devops-learning"
DEST="Docker/elk-logging"
MAX_RETRIES=5
POWER_OFF=false

if [[ "${1:-}" == "--poweroff" ]]; then
    POWER_OFF=true
elif [[ $# -gt 0 ]]; then
    echo "Usage: ./deploy-elk.sh [--poweroff]"
    exit 1
fi

log() { echo -e "\n[$(date '+%F %T')] $*"; }
fail() { echo "ERROR: $*" >&2; exit 1; }

[[ -d "$PROJECT" ]] || fail "ELK project directory not found."
[[ -d "$REPO/.git" ]] || fail "Git repository not found."
[[ -f "$PROJECT/.env.example" ]] || fail ".env.example missing."

cd "$PROJECT"

log "Checking Docker"
docker info >/dev/null
docker compose -f docker-compose.yml config -q
docker compose -f docker-compose.apps.yml config -q

if [[ ! -f .env ]]; then
    chmod +x scripts/*.sh setup/setup.sh
    ./scripts/setup-host.sh
fi

[[ -f .env ]] || fail ".env file missing."

log "Pulling ELK images sequentially with retries"

mapfile -t SERVICES < <(docker compose -f docker-compose.yml config --services)

for service in "${SERVICES[@]}"; do
    success=false

    for attempt in $(seq 1 "$MAX_RETRIES"); do
        log "Pulling $service (attempt $attempt/$MAX_RETRIES)"

        if docker compose -f docker-compose.yml pull "$service"; then
            success=true
            break
        fi

        if (( attempt < MAX_RETRIES )); then
            delay=$((attempt * 20))
            log "Download failed. Retrying in $delay seconds..."
            sleep "$delay"
        fi
    done

    [[ "$success" == true ]] || fail "Could not download $service after $MAX_RETRIES attempts."
done

log "Starting ELK stack and demo applications"
chmod +x scripts/*.sh setup/setup.sh
./scripts/start.sh

log "Running ELK health check"
./scripts/health.sh

log "Checking Git repository"
BRANCH=$(git -C "$REPO" branch --show-current)
[[ -n "$BRANCH" ]] || fail "No Git branch selected."
git -C "$REPO" remote get-url origin >/dev/null || fail "Git origin missing."

log "Copying safe project files to GitHub repository"
mkdir -p "$REPO/$DEST"

tar -C "$PROJECT" \
    --exclude='./.git' \
    --exclude='./.env' \
    --exclude='./.env.*' \
    --exclude='./certs' \
    --exclude='./auth' \
    --exclude='./data' \
    --exclude='./backups' \
    --exclude='./*.pem' \
    --exclude='./*.key' \
    --exclude='./*.crt' \
    --exclude='./*.tar' \
    --exclude='./*.tar.gz' \
    --exclude='./*.log' \
    -cf - . | tar -C "$REPO/$DEST" -xf -

cp "$PROJECT/.env.example" "$REPO/$DEST/.env.example"
mkdir -p "$REPO/$DEST/backups"
touch "$REPO/$DEST/backups/.gitkeep"

log "Staging only the ELK project"
git -C "$REPO" add -- "$DEST"

STAGED=$(git -C "$REPO" diff --cached --name-only)

if [[ -n "$STAGED" ]]; then
    while IFS= read -r file; do
        [[ "$file" == "$DEST/"* ]] || fail "Unexpected staged file: $file"

        case "$file" in
            */.env|*/.env.*|*.pem|*.key|*.crt|*/auth/*|*/certs/*|*/data/*|*.tar|*.tar.gz)
                fail "Potential secret or generated file staged: $file"
                ;;
        esac
    done <<< "$STAGED"

    git -C "$REPO" diff --cached --check

    if ! git -C "$REPO" diff --cached --quiet; then
        git -C "$REPO" commit -m "Add Docker ELK logging project"
    fi
else
    log "No new changes to commit."
fi

log "Pushing to GitHub"
git -C "$REPO" push -u origin "$BRANCH"

log "SUCCESS: Project pushed to GitHub."
echo "https://github.com/PradumanRai/devops-learning/tree/$BRANCH/$DEST"

if [[ "$POWER_OFF" == true ]]; then
    echo "VM will shut down in 30 seconds. Press Ctrl+C to cancel."
    sleep 30
    sudo systemctl poweroff
else
    echo "VM remains ON."
    echo "To shut down automatically after a successful push, run:"
    echo "./deploy-elk.sh --poweroff"
fi
