#!/usr/bin/env bash
# Lists repositories and tags via the registry HTTP API.
set -euo pipefail
. "$(dirname "$0")/lib.sh"
get_creds
api() { curl -fsS --cacert "$CA" -u "$REGISTRY_USER:$REGISTRY_PASS" "https://$REGISTRY/v2/$1"; }
repos=$(api _catalog | python3 -c 'import sys,json; print("\n".join(json.load(sys.stdin).get("repositories") or []))')
[ -z "$repos" ] && { echo "(registry is empty)"; exit 0; }
for r in $repos; do
  tags=$(api "$r/tags/list" | python3 -c 'import sys,json; print(", ".join(json.load(sys.stdin).get("tags") or []))')
  echo "$r: ${tags:-<no tags>}"
done
