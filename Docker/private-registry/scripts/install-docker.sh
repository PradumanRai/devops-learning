#!/usr/bin/env bash
# Installs Docker, Compose, and openssl on Ubuntu if missing.
set -euo pipefail
if command -v docker >/dev/null 2>&1; then
  echo ">> Docker already installed."
else
  echo ">> Installing Docker..."
  sudo apt-get update
  sudo apt-get install -y docker.io openssl curl python3 ca-certificates
  sudo systemctl enable --now docker
  sudo usermod -aG docker "$USER" || true
fi
if ! docker compose version >/dev/null 2>&1 && ! sudo docker compose version >/dev/null 2>&1 \
   && ! command -v docker-compose >/dev/null 2>&1; then
  echo ">> Installing Docker Compose..."
  sudo apt-get install -y docker-compose-v2 2>/dev/null \
    || sudo apt-get install -y docker-compose-plugin 2>/dev/null \
    || sudo apt-get install -y docker-compose
fi
sudo apt-get install -y openssl curl python3 >/dev/null
echo ">> Done. (If newly installed, log out/in or run 'newgrp docker' to use docker without sudo.)"
