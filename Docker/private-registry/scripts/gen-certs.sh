#!/usr/bin/env bash
# Creates a private CA and a TLS server certificate for the registry.
# Usage: scripts/gen-certs.sh [--force]
set -euo pipefail
. "$(dirname "$0")/lib.sh"
cd "$ROOT"
mkdir -p certs
if [ -f certs/server.crt ] && [ "${1:-}" != "--force" ]; then
  echo ">> Certs already exist (use --force to regenerate)."; exit 0
fi

# Build Subject Alternative Names
SAN="DNS:localhost,IP:127.0.0.1"
add_san() {
  if [[ "$1" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]]; then SAN="$SAN,IP:$1"; else SAN="$SAN,DNS:$1"; fi
}
[ "$REGISTRY_HOST" != "localhost" ] && add_san "$REGISTRY_HOST"
IFS=',' read -ra EXTRA <<< "${EXTRA_SANS:-}"
for s in "${EXTRA[@]:-}"; do [ -n "$s" ] && add_san "$s"; done
echo ">> Certificate SANs: $SAN"

cd certs
openssl genrsa -out ca.key 4096 2>/dev/null
openssl req -x509 -new -nodes -key ca.key -sha256 -days 3650 \
  -subj "/CN=Private Registry CA" -out ca.crt

openssl genrsa -out server.key 2048 2>/dev/null
openssl req -new -key server.key -subj "/CN=$REGISTRY_HOST" -out server.csr
cat > san.ext <<EXT
subjectAltName=$SAN
basicConstraints=CA:FALSE
keyUsage=digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth
EXT
openssl x509 -req -in server.csr -CA ca.crt -CAkey ca.key -CAcreateserial \
  -out server.crt -days 365 -sha256 -extfile san.ext 2>/dev/null
rm -f server.csr san.ext ca.srl
chmod 600 ca.key server.key
chmod 644 ca.crt server.crt
openssl verify -CAfile ca.crt server.crt
echo ">> Created certs/ca.crt (distribute to clients), certs/server.crt, certs/server.key"
echo ">> Keep certs/ca.key private; it can sign certificates your clients will trust."
