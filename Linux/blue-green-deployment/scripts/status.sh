#!/usr/bin/env bash
source "$(dirname "$0")/lib.sh"
echo "Active:   $(get_active)"
echo "Previous: $(get_previous)"
echo "Nginx upstream: $(cat nginx/upstream/active.conf)"
echo "Live response:  $(curl -s http://localhost:8080/ || echo unreachable)"
$DC --profile blue --profile green ps
