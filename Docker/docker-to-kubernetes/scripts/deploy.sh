#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
if grep -q 'YOUR_DOCKERHUB_USERNAME' k8s/deployment.yaml; then
  echo "Update the image in k8s/deployment.yaml before deploying to a remote cluster."
  echo "For a local cluster, replace it with the image tag loaded into that cluster."
  exit 2
fi
kubectl apply --dry-run=client -k k8s/
kubectl apply -k k8s/
kubectl rollout status deployment/web -n docker-migration --timeout=120s
kubectl get pods,svc,pvc,ingress -n docker-migration
