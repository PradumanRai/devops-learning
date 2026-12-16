#!/usr/bin/env sh
# Creates .env with random secrets. Safe to re-run: refuses to overwrite an existing .env.
set -eu
cd "$(dirname "$0")/.."
[ -f .env ] && { echo ".env already exists - delete it first if you really want new secrets."; exit 1; }
rand() { head -c 48 /dev/urandom | od -An -tx1 | tr -d ' \n' | cut -c1-"$1"; }
sed -e "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=$(rand 24)|" \
    -e "s|^JWT_SECRET=.*|JWT_SECRET=$(rand 64)|" \
    -e "s|^ADMIN_PASSWORD=.*|ADMIN_PASSWORD=$(rand 16)|" \
    -e "s|^GRAFANA_PASSWORD=.*|GRAFANA_PASSWORD=$(rand 16)|" .env.example > .env
chmod 600 .env
echo "Created .env. Admin login:"
grep -E '^(ADMIN_USERNAME|ADMIN_PASSWORD)=' .env
