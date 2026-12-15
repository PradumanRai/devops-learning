#!/usr/bin/env bash
set -euo pipefail
NS="${1:-docker-migration}"
kubectl get deployment,replicaset,pods,service,pvc,ingress -n "$NS"
kubectl rollout status deployment/web -n "$NS"
echo
echo "For an application test, run in another terminal:"
echo "  kubectl port-forward -n $NS svc/web 8080:80"
echo "Then:"
echo "  curl http://localhost:8080/health"
echo "  curl http://localhost:8080/config"
echo "  curl http://localhost:8080/visits"
