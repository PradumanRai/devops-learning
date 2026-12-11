#!/bin/bash
# Container start-up: save env for cron, install the crontab, optionally run one backup, start crond.
set -euo pipefail

BACKUP_SCHEDULE="${BACKUP_SCHEDULE:-0 2 * * *}"
RESTORE_TEST_SCHEDULE="${RESTORE_TEST_SCHEDULE:-0 3 * * *}"

# Cron jobs start with an empty environment, so write our settings to a file the scripts source
{
  for v in POSTGRES_HOST POSTGRES_PORT POSTGRES_DB POSTGRES_USER POSTGRES_PASSWORD \
           KEEP_DAILY KEEP_WEEKLY KEEP_MONTHLY NOTIFY_WEBHOOK_URL \
           RESTORE_TEST_TABLE RESTORE_TEST_MIN_ROWS TZ; do
    printf 'export %s=%q\n' "$v" "${!v:-}"
  done
} > /etc/backup.env
chmod 600 /etc/backup.env

cat > /etc/crontabs/root <<CRON
${BACKUP_SCHEDULE} /opt/backup/backup-all.sh >> /proc/1/fd/1 2>&1
${RESTORE_TEST_SCHEDULE} /opt/backup/test-restore.sh >> /proc/1/fd/1 2>&1
CRON

echo "Backup schedule:       ${BACKUP_SCHEDULE}"
echo "Restore test schedule: ${RESTORE_TEST_SCHEDULE}"
echo "Retention:             daily=${KEEP_DAILY:-7} weekly=${KEEP_WEEKLY:-4} monthly=${KEEP_MONTHLY:-6}"

if [ "${RUN_ON_START:-true}" = "true" ]; then
  echo "Waiting for PostgreSQL ..."
  until pg_isready -h "${POSTGRES_HOST:-db}" -p "${POSTGRES_PORT:-5432}" -q; do sleep 2; done
  /opt/backup/backup-all.sh || echo "Initial backup failed (see log above)"
fi

exec crond -f -l 8 -L /dev/stdout
