from datetime import timedelta

import psycopg

from app import gmail_api, tg
from app.db import get_conn, get_settings, kv_get, kv_set
from app.timeparse import hm, now_local
import asyncio
import os
import redis

import app.proposals as proposals
_health_state: dict[str, tuple[str, float]] = {}


async def _health_alerts() -> None:
    """Report unhealthy dependencies once per recovery cycle, then re-alert daily."""
    checks = {"database": False}
    try:
        from app.db import check_db
        checks["database"] = check_db()
    except Exception:
        pass
    redis_url = os.getenv("REDIS_URL", "").strip()
    if redis_url:
        checks["Redis"] = False
        try:
            checks["Redis"] = bool(redis.from_url(redis_url, socket_connect_timeout=3).ping())
        except Exception:
            pass
    token_file = os.getenv("GOOGLE_TOKEN_FILE", "/secrets/google-token.json")
    if not os.path.exists(token_file):
        checks["Google access"] = False
    else:
        checks["Google access"] = True
    for label, healthy in checks.items():
        state_key = f"health:{label}"
        prev, last_alert = _health_state.get(label, ("unknown", 0.0))
        current = "ok" if healthy else "failed"
        if current == "failed" and prev != "failed":
            await tg.send(f"🚨 FlowPilot health alert: {label} is unavailable. Check the server and /status.")
            import time
            last_alert = time.time()
        elif current == "failed" and prev == "failed":
            import time
            if time.time() - last_alert > 24 * 3600:
                await tg.send(f"🚨 FlowPilot health alert: {label} is still unavailable.")
                last_alert = time.time()
        elif current == "ok" and prev == "failed":
            await tg.send(f"✅ FlowPilot health recovered: {label} is back online.")
        _health_state[label] = (current, last_alert)


async def build_digest() -> str:
    now = now_local()
    day0 = now.replace(hour=0, minute=0, second=0, microsecond=0)
    lines = [f"☀️ Daily digest — {now:%A %d %B}"]
    with get_conn() as conn:
        meets = conn.execute(
            "SELECT title, attendee, start_at FROM meetings WHERE start_at >= %s AND start_at < %s "
            "AND status <> 'Cancelled' ORDER BY start_at", (day0, day0 + timedelta(days=1))).fetchall()
        pending = conn.execute("SELECT count(*) AS n FROM proposals WHERE status = 'pending'").fetchone()["n"]
        vip = conn.execute(
            "SELECT count(*) AS n FROM processed_emails WHERE category IN ('VIP','Important') "
            "AND action <> 'baseline' AND created_at > now() - interval '24 hours'").fetchone()["n"]
    lines.append(f"\n📅 Today's meetings: {len(meets)}")
    for m in meets[:10]:
        who = f" · {m['attendee']}" if m["attendee"] else ""
        lines.append(f"  • {m['start_at']:%H:%M} {m['title']}{who}")
    lines.append(f"\n🕓 Waiting for your approval: {pending}")
    lines.append(f"⭐ VIP/Important emails (24h): {vip}")
    try:
        unread = await gmail_api.inbox_unread()
        if unread is not None:
            lines.append(f"📬 Unread in inbox: {unread}")
    except Exception:
        pass
    return "\n".join(lines)


async def _reminders(cfg: dict) -> None:
    now = now_local()
    until = now + timedelta(minutes=cfg["reminder_minutes"])
    with get_conn() as conn:
        rows = conn.execute(
            "UPDATE meetings SET reminded = TRUE WHERE reminded = FALSE AND status <> 'Cancelled' "
            "AND start_at > %s AND start_at <= %s RETURNING title, attendee, start_at, duration_minutes, gcal_link",
            (now, until)).fetchall()
    for r in rows:
        mins = max(1, int((r["start_at"] - now).total_seconds() // 60))
        who = f"\nWith: {r['attendee']}" if r["attendee"] else ""
        link = f"\n{r['gcal_link']}" if r["gcal_link"] else ""
        await tg.send(f"⏰ In {mins} min: {r['title']}\n{r['start_at']:%H:%M} ({r['duration_minutes']} min){who}{link}")


async def _digest(cfg: dict) -> None:
    now = now_local()
    h, m = hm(cfg["digest_time"])
    due = now.replace(hour=h, minute=m, second=0, microsecond=0)
    today = now.strftime("%Y-%m-%d")
    if now >= due and now < due + timedelta(hours=4) and kv_get("digest_last") != today:
        kv_set("digest_last", today)
        await tg.send(await build_digest())


async def scheduler_loop() -> None:
    await asyncio.sleep(15)
    while True:
        try:
            if tg.is_configured():
                await _health_alerts()
                cfg = get_settings()
                if cfg["telegram_notify"] and cfg["reminders"]:
                    await _reminders(cfg)
                if cfg["telegram_notify"] and cfg["daily_digest"]:
                    await _digest(cfg)
            proposals.expire_old()
        except psycopg.Error as exc:
            print(f"[scheduler] db: {type(exc).__name__}", flush=True)
        except Exception as exc:
            print(f"[scheduler] {type(exc).__name__}: {exc}", flush=True)
        await asyncio.sleep(60)
