#!/usr/bin/env bash
# Deletes a tag's manifest. Run scripts/gc.sh afterwards to reclaim disk space.
# Usage: scripts/delete-image.sh <repo>:<tag>   e.g. test/alpine:1.0
set -euo pipefail
. "$(dirname "$0")/lib.sh"
REF="${1:?Usage: $0 <repo>:<tag>}"; REPO="${REF%%:*}"; TAG="${REF##*:}"
get_creds
ACCEPT="application/vnd.docker.distribution.manifest.v2+json,application/vnd.oci.image.manifest.v1+json,application/vnd.oci.image.index.v1+json,application/vnd.docker.distribution.manifest.list.v2+json"
DIGEST=$(curl -fsSI --cacert "$CA" -u "$REGISTRY_USER:$REGISTRY_PASS" -H "Accept: $ACCEPT" \
  "https://$REGISTRY/v2/$REPO/manifests/$TAG" | tr -d '\r' | awk -F': ' 'tolower($1)=="docker-content-digest"{print $2}')
[ -n "$DIGEST" ] || { echo "Could not find $REF" >&2; exit 1; }
curl -fsS -X DELETE --cacert "$CA" -u "$REGISTRY_USER:$REGISTRY_PASS" "https://$REGISTRY/v2/$REPO/manifests/$DIGEST"
echo ">> Deleted $REF ($DIGEST). Run scripts/gc.sh to free disk space."
