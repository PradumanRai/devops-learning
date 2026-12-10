#!/usr/bin/env bash
# FlowPilot consistent local backup. Protect the destination: it contains email metadata and OAuth credentials.
set -euo pipefail
umask 077
APP_DIR="${FLOWPILOT_DIR:-$HOME/FlowPilot}"
BACKUP_DIR="${BACKUP_DIR:-$APP_DIR/data/backups}"
RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-14}"
mkdir -p "$BACKUP_DIR"
chmod 700 "$BACKUP_DIR"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
TMP="$(mktemp -d "$BACKUP_DIR/.flowpilot-$STAMP.XXXXXX")"
cleanup(){ [[ -z "${TMP:-}" ]] || rm -rf "$TMP"; }
trap cleanup EXIT
env_value(){
  local name="$1" value="${!1:-}"
  if [[ -z "$value" && -f "$APP_DIR/.env" ]]; then
    value="$(grep -m1 "^${name}=" "$APP_DIR/.env" | cut -d= -f2- | tr -d '\r' || true)"
    value="${value%\"}"; value="${value#\"}"; value="${value%\'}"; value="${value#\'}"
  fi
  printf '%s' "$value"
}
on_error(){
  local token chat
  token="$(env_value TELEGRAM_BOT_TOKEN)"; chat="$(env_value TELEGRAM_CHAT_ID)"
  if [[ -n "$token" && -n "$chat" ]] && command -v curl >/dev/null 2>&1; then
    curl -fsS --max-time 8 "https://api.telegram.org/bot${token}/sendMessage" \
      --data-urlencode "chat_id=${chat}" \
      --data-urlencode "text=🚨 FlowPilot backup failed on $(hostname). Check $APP_DIR/data/backup.log and disk/database health." >/dev/null || true
  fi
}
trap on_error ERR

if [[ -f "$APP_DIR/.env" ]]; then
  DATABASE_URL="$(env_value DATABASE_URL)"
fi
: "${DATABASE_URL:?DATABASE_URL is required (export it or set it in $APP_DIR/.env)}"
pg_dump "$DATABASE_URL" --no-owner --no-privileges --format=custom --file="$TMP/database.dump"
[[ ! -d "$APP_DIR/data/attachments" ]] || cp -a "$APP_DIR/data/attachments" "$TMP/attachments"
[[ ! -d "$APP_DIR/secrets" ]] || cp -a "$APP_DIR/secrets" "$TMP/google-secrets"
chmod -R go-rwx "$TMP"
tar -C "$TMP" -czf "$BACKUP_DIR/flowpilot-$STAMP.tar.gz" .
chmod 600 "$BACKUP_DIR/flowpilot-$STAMP.tar.gz"
# Verify archive integrity before reporting success.
tar -tzf "$BACKUP_DIR/flowpilot-$STAMP.tar.gz" >/dev/null
find "$BACKUP_DIR" -maxdepth 1 -type f -name 'flowpilot-*.tar.gz' -mtime "+$RETENTION_DAYS" -delete
echo "Backup complete: $BACKUP_DIR/flowpilot-$STAMP.tar.gz"
