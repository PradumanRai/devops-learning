#!/usr/bin/env bash
# Installs Docker + Git on Ubuntu and runs the app locally.
set -euo pipefail

if ! command -v docker >/dev/null 2>&1; then
  echo ">> Installing Docker..."
  sudo apt-get update
  sudo apt-get install -y docker.io git curl python3-pip python3-venv
  sudo systemctl enable --now docker
  sudo usermod -aG docker "$USER"
  echo ">> Added $USER to the docker group. Log out/in (or run: newgrp docker) to use docker without sudo."
else
  echo ">> Docker already installed."
fi
