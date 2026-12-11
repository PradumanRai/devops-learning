#!/usr/bin/env bash
# One-shot setup: Docker, certs, admin user, start registry, trust CA locally.
# Usage: ./setup.sh [host-or-ip]     (default: this machine's first IP)
set -euo pipefail
cd "$(dirname "$0")"
chmod +x scripts/*.sh

./scripts/install-docker.sh

HOST="${1:-$(hostname -I 2>/dev/null | awk '{print $1}')}"
HOST="${HOST:-localhost}"
if [ ! -f .env ]; then
  cp .env.example .env
  sed -i "s|^REGISTRY_HOST=.*|REGISTRY_HOST=$HOST|" .env
fi
echo ">> Registry address: $HOST:5000"

. scripts/lib.sh
init_docker

./scripts/gen-certs.sh

if [ ! -f auth/htpasswd ]; then
  read -rp "Create admin username [admin]: " U; U="${U:-admin}"
  ./scripts/add-user.sh "$U"
fi

mkdir -p data
$COMPOSE up -d
./scripts/trust-ca.sh

sleep 3
CODE=$(curl -s -o /dev/null -w '%{http_code}' --cacert certs/ca.crt "https://$REGISTRY/v2/" || true)
echo ">> GET /v2/ without credentials returned HTTP $CODE (401 = TLS and auth are working)"
echo
echo "Next: ./scripts/test-push-pull.sh"
echo "Other machines: copy certs/ca.crt and follow the README 'Connect other machines' section."
