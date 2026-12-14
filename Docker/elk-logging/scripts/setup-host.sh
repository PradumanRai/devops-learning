#!/usr/bin/env bash
# Prepares an Ubuntu VM: Docker, kernel setting for Elasticsearch, .env with random passwords.
set -euo pipefail
cd "$(dirname "$0")/.."

if ! command -v docker >/dev/null 2>&1; then
  echo ">> Installing Docker..."
  sudo apt-get update
  sudo apt-get install -y docker.io curl python3 openssl
  sudo systemctl enable --now docker
  sudo usermod -aG docker "$USER" || true
fi
if ! docker compose version >/dev/null 2>&1 && ! sudo docker compose version >/dev/null 2>&1; then
  echo ">> Installing Docker Compose plugin..."
  sudo apt-get update
  sudo apt-get install -y docker-compose-v2 2>/dev/null || sudo apt-get install -y docker-compose-plugin
fi

echo ">> Setting vm.max_map_count=262144 (required by Elasticsearch)"
sudo sysctl -w vm.max_map_count=262144 >/dev/null
echo "vm.max_map_count=262144" | sudo tee /etc/sysctl.d/99-elasticsearch.conf >/dev/null

if [ ! -f .env ]; then
  echo ">> Generating .env with random passwords"
  cp .env.example .env
  sed -i "s|^ELASTIC_PASSWORD=.*|ELASTIC_PASSWORD=$(openssl rand -hex 12)|" .env
  sed -i "s|^KIBANA_PASSWORD=.*|KIBANA_PASSWORD=$(openssl rand -hex 12)|" .env
  sed -i "s|^LOGSTASH_WRITER_PASSWORD=.*|LOGSTASH_WRITER_PASSWORD=$(openssl rand -hex 12)|" .env
  sed -i "s|^KIBANA_ENCRYPTION_KEY=.*|KIBANA_ENCRYPTION_KEY=$(openssl rand -hex 16)|" .env
  chmod 600 .env
fi

mem_mb=$(awk '/MemTotal/ {print int($2/1024)}' /proc/meminfo)
[ "$mem_mb" -lt 3500 ] && echo "!! Only ${mem_mb} MB RAM. Set ES_HEAP=512m and LS_HEAP=256m in .env, or expect OOM kills."
echo ">> Host ready. Next: ./scripts/start.sh"
