#!/usr/bin/env bash
# Backs up images, users and certs into backups/. The archive contains private keys.
set -euo pipefail
. "$(dirname "$0")/lib.sh"
mkdir -p "$ROOT/backups"
OUT="$ROOT/backups/registry-backup-$(date +%Y%m%d-%H%M%S).tar.gz"
umask 077
sudo tar -C "$ROOT" -czf "$OUT" data auth certs config.yml docker-compose.yml .env 2>/dev/null || \
sudo tar -C "$ROOT" -czf "$OUT" data auth certs config.yml docker-compose.yml
sudo chown "$USER" "$OUT"
echo ">> Backup written to $OUT"
