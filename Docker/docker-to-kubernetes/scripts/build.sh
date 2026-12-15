#!/usr/bin/env bash
set -euo pipefail
IMAGE="${1:-docker-to-kubernetes:1.0.0}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
docker build -t "$IMAGE" .
echo "Built image: $IMAGE"
