#!/usr/bin/env bash
set -euo pipefail
echo "This deletes the docker-migration namespace and its namespaced resources."
echo "PVC deletion may cause provisioned storage to be deleted depending on reclaim policy."
read -r -p "Continue? Type DELETE: " answer
[[ "$answer" == "DELETE" ]] || { echo "Cancelled."; exit 0; }
kubectl delete namespace docker-migration
