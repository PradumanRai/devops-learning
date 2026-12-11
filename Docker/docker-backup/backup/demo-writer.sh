#!/bin/bash
# DEMO ONLY: simulates a live app. Every 10s it inserts a row in PostgreSQL and writes to a volume.
set -u
export PGHOST="${POSTGRES_HOST:-db}" PGUSER="$POSTGRES_USER" PGPASSWORD="$POSTGRES_PASSWORD" PGDATABASE="$POSTGRES_DB"
mkdir -p /data/uploads
until pg_isready -q; do sleep 2; done
n=0
while true; do
  n=$((n + 1))
  psql -v ON_ERROR_STOP=1 -qc "INSERT INTO events(message) VALUES ('tick $n')" || true
  echo "$(date '+%F %T') tick $n" >> /data/activity.log
  if [ $((n % 3)) -eq 0 ]; then echo "uploaded file number $n" > "/data/uploads/file_$n.txt"; fi
  sleep 10
done
