#!/usr/bin/env bash
set -euo pipefail
kubectl rollout undo deployment/web -n docker-migration
kubectl rollout status deployment/web -n docker-migration
kubectl rollout history deployment/web -n docker-migration
