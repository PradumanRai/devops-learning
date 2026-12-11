#!/usr/bin/env bash
# Run tests, build the image, and start the container locally.
set -euo pipefail
cd "$(dirname "$0")"

echo ">> Running tests in a virtualenv..."
python3 -m venv .venv
. .venv/bin/activate
pip install -q -r requirements.txt
python -m pytest -v
deactivate

echo ">> Building image..."
docker build -t docker-cicd-demo:local .

echo ">> Starting container on port 8080..."
docker rm -f app-local >/dev/null 2>&1 || true
docker run -d --name app-local -p 8080:5000 docker-cicd-demo:local
sleep 4
curl -fsS http://localhost:8080/health && echo
echo ">> Running at http://localhost:8080"
echo "   Stop with: docker rm -f app-local"
