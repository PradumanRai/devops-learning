#!/usr/bin/env bash
# Makes THIS machine's Docker daemon trust the registry CA.
# On other client machines: copy certs/ca.crt there and run:
#   sudo mkdir -p /etc/docker/certs.d/<host>:5000 && sudo cp ca.crt /etc/docker/certs.d/<host>:5000/ca.crt
set -euo pipefail
. "$(dirname "$0")/lib.sh"
DEST="/etc/docker/certs.d/$REGISTRY"
sudo mkdir -p "$DEST"
sudo cp "$CA" "$DEST/ca.crt"
echo ">> Docker now trusts the registry CA at $DEST (no restart required)."
