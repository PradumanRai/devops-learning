import os

import redis
from fastapi import APIRouter, Body
import psycopg

from app import tg
from app.db import check_db, get_conn, get_settings, save_settings
from app.google_auth import TOKEN_FILE, granted_scopes
from app.security import auth_enabled

router = APIRouter()


def _redis() -> bool:
    try:
        return bool(redis.from_url(os.getenv("REDIS_URL", ""), socket_connect_timeout=3).ping())
    except Exception:
        return False


@router.get("/health/live")
def live():
    return {"status": "alive"}


@router.get("/auth/required")
def auth_required():
    return {"required": auth_enabled()}


@router.get("/settings")
def read_settings():
    return get_settings()


@router.put("/settings")
def write_settings(patch: dict = Body(...)):
    return save_settings(patch)


@router.get("/integrations/status")
async def integrations_status():
    scope = granted_scopes() if TOKEN_FILE.exists() else ""
    telegram_me = await tg.call("getMe") if tg.is_configured() else None
    return {
        "gmail": "gmail" in scope,
        "gmail_send": "gmail.send" in scope,
        "calendar": "calendar" in scope,
        "telegram": bool(telegram_me and telegram_me.get("ok")),
        "telegram_configured": tg.is_configured(),
        "postgres": check_db(),
        "redis": _redis(),
        "secured": auth_enabled(),
    }


@router.get("/audit")
def audit_log(limit: int = 50):
    try:
        with get_conn() as conn:
            rows = conn.execute("SELECT id, actor, action, detail, created_at FROM audit_log "
                                "ORDER BY id DESC LIMIT %s", (max(1, min(limit, 200)),)).fetchall()
        return {"audit": rows}
    except psycopg.Error:
        return {"audit": []}
