import asyncio
import os
import re
import time
from pathlib import Path

import httpx
import psycopg
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app import gmail_api, proposals, tg
from app.email_intelligence import analyze
from app.db import audit, get_conn, get_settings, kv_get, kv_set
from app.google_auth import TOKEN_FILE, get_access_token
from app.meetings_api import pick_slot, schedule
from app.timeparse import guess_start

router = APIRouter()
GMAIL = gmail_api.GMAIL
ATTACH_DIR = Path(os.getenv("ATTACH_DIR", "/data/attachments"))
MAX_SAVE_BYTES = 15_000_000
MAX_TG_FILE_BYTES = 20_000_000
INTENT = re.compile(
    r"\b(meeting|meet|call|schedule|catch[- ]?up|discuss|discussion|sync|appointment|demo|"
    r"interview|invite|availability|zoom|teams|google meet)\b", re.I)
EMOJI = {"VIP": "⭐", "Important": "🔹", "Unknown": "❓", "Regular": "📧"}

_lock = asyncio.Lock()


def _safe_name(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._ -]", "_", name).strip(" .") or "attachment"


def _contacts_by_email() -> dict:
    with get_conn() as conn:
        rows = conn.execute("SELECT name, email, category, auto_schedule FROM contacts").fetchall()
    return {r["email"].lower(): r for r in rows}


async def alert_once(key: str, text: str, hours: float = 6) -> None:
    """Send an operational alert to Telegram at most once per `hours`."""
    try:
        last = float(kv_get(f"alert:{key}", "0") or 0)
        if time.time() - last < hours * 3600:
            return
        kv_set(f"alert:{key}", str(time.time()))
    except Exception:
        return
    await tg.send(text)


async def _process(gid: str, cfg: dict, contacts: dict, first_run: bool, summary: dict) -> None:
    m = await gmail_api.fetch_message(gid)
    insight = await analyze(m["subject"], m["body"])
    contact = contacts.get(m["address"])
    category = contact["category"] if contact else "Unknown"
    text = f"{m['subject']}\n{m['body'][:5000]}"
    actions: list[str] = []

    with get_conn() as conn:
        claimed = conn.execute(
            "INSERT INTO processed_emails (gmail_id, sender, address, subject, action, category) "
            "VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING gmail_id",
            (gid, m["sender"], m["address"], m["subject"][:300], "baseline" if first_run else "", category)).fetchone()
    if not claimed:
        return
    summary["new"] += 1
    if first_run:
        return

    with get_conn() as conn:
        conn.execute("UPDATE processed_emails SET summary = %s, meeting_request = %s WHERE gmail_id = %s",
                     (insight["summary"], insight["meeting_request"], gid))

    low = text.lower()
    urgent = any(k.lower() in low for k in cfg["urgent_keywords"])
    alert = cfg["telegram_notify"] and (
        category in ("VIP", "Important") or urgent or (category == "Unknown" and cfg["alert_unknown"]))

    # ── Telegram alert with action buttons ──
    if alert:
        preview = insight["summary"] or re.sub(r"\s+", " ", m["body"]).strip()[:350]
        head = f"{'🚨 URGENT · ' if urgent else ''}{EMOJI.get(category, '📧')} [{category}] {m['sender']}"
        msg = f"{head}\n✉ {m['address']}\n📌 {m['subject']}\n\n{preview}"
        buttons = tg.email_buttons(gid, len(m["attachments"]))
        if category == "Unknown":
            buttons.append([("⭐ Save as VIP", f"ct:{gid}:V"), ("🔹 Important", f"ct:{gid}:I"), ("👤 Regular", f"ct:{gid}:R")])
        if await tg.send(msg, buttons):
            actions.append("alerted")
            summary["alerts"] += 1

    # ── attachments: save to disk and/or forward to Telegram ──
    wants_save = cfg["extract_attachments"]
    wants_forward = alert and cfg["forward_attachments"]
    if m["attachments"] and (wants_save or wants_forward):
        saved = 0
        folder = ATTACH_DIR / gid
        for a in m["attachments"][:10]:
            if a["size"] > MAX_SAVE_BYTES:
                continue
            try:
                data = await gmail_api.fetch_attachment(gid, a["attachmentId"])
            except HTTPException:
                continue
            name = _safe_name(a["filename"])
            if wants_save:
                folder.mkdir(parents=True, exist_ok=True)
                path = folder / name
                path.write_bytes(data)
                with get_conn() as conn:
                    conn.execute("INSERT INTO attachments (gmail_id, sender, filename, path, size) VALUES (%s,%s,%s,%s,%s)",
                                 (gid, m["address"], name, str(path), len(data)))
                saved += 1
            if wants_forward and len(data) <= MAX_TG_FILE_BYTES:
                await tg.send_document(name, data, caption=m["subject"])
        if saved:
            actions.append(f"{saved} file(s) saved")
            summary["attachments"] += saved

    # ── auto-schedule ──
    if cfg["auto_schedule_enabled"] and contact:
        allowed = contact["auto_schedule"] or category in cfg["auto_schedule_categories"]
        intent = insight["meeting_request"] if cfg["require_meeting_keywords"] else True
        if allowed and intent:
            minutes = cfg["duration_minutes"]
            preferred = guess_start(text, cfg["default_time"])
            start, note = await pick_slot(preferred, minutes, cfg)
            title = (insight["meeting_title"] or f"Meeting: {m['subject']}")[:120]
            if start is None:
                await tg.send(f"📅 {m['sender']} asked for a meeting, but {note}", [[("📅 Pick a time", f"sched:{gid}")]])
                actions.append("no-free-slot")
            elif cfg["require_approval"]:
                pid = await proposals.create(gid, title, m["address"], start, minutes, m["sender"], m["subject"], note)
                actions.append(f"proposal #{pid}")
                summary["proposals"] += 1
            else:
                done = await schedule(title, m["address"], start, minutes, "auto", cfg["send_invites"])
                actions.append("scheduled")
                summary["scheduled"] += 1
                if cfg["telegram_notify"]:
                    extra = f"\n⚠ {note}" if note else ""
                    extra += f"\n⚠ {done['warning']}" if done.get("warning") else ""
                    await tg.send(f"📅 Meeting booked with {m['sender']}\n{title}\n{start:%a %d %b %Y, %H:%M} ({minutes} min){extra}")

    if actions:
        with get_conn() as conn:
            conn.execute("UPDATE processed_emails SET action = %s WHERE gmail_id = %s", (", ".join(actions), gid))


async def _sync() -> dict:
    cfg = get_settings()
    token = await get_access_token()
    summary = {"checked": 0, "new": 0, "alerts": 0, "scheduled": 0, "proposals": 0, "attachments": 0, "baseline": False}
    async with httpx.AsyncClient(timeout=30) as http:
        r = await http.get(f"{GMAIL}/messages", headers={"Authorization": f"Bearer {token}"},
                           params={"maxResults": 50, "labelIds": "INBOX", "q": "newer_than:2d"})
    if r.status_code in (401, 403):
        raise HTTPException(status_code=403, detail="Gmail permission missing. Connect Google again.")
    r.raise_for_status()
    ids = [x["id"] for x in r.json().get("messages", [])]
    summary["checked"] = len(ids)
    if not ids:
        return summary
    with get_conn() as conn:
        seen = {row["gmail_id"] for row in conn.execute(
            "SELECT gmail_id FROM processed_emails WHERE gmail_id = ANY(%s)", (ids,))}
        first_run = conn.execute("SELECT 1 FROM processed_emails LIMIT 1").fetchone() is None
    summary["baseline"] = first_run
    contacts = _contacts_by_email()
    for gid in reversed([i for i in ids if i not in seen]):
        try:
            await _process(gid, cfg, contacts, first_run, summary)
        except Exception as exc:
            print(f"[sync] message {gid}: {type(exc).__name__}: {exc}", flush=True)
            audit("sync.error", f"{gid}: {type(exc).__name__}")
    return summary


async def sync_once() -> dict:
    if _lock.locked():
        return {"busy": True, "checked": 0, "new": 0, "alerts": 0, "scheduled": 0, "proposals": 0,
                "attachments": 0, "baseline": False}
    async with _lock:
        return await _sync()


async def sync_loop() -> None:
    await asyncio.sleep(10)
    while True:
        delay = 120
        try:
            delay = max(30, int(get_settings()["poll_seconds"]))
            if TOKEN_FILE.exists():
                await renew_gmail_watch()
                await sync_once()
        except HTTPException as exc:
            print(f"[sync] {exc.detail}", flush=True)
            if exc.status_code in (401, 403):
                await alert_once("google", "⚠ FlowPilot can't access Google any more. Open Integrations and click Reconnect Google.")
        except Exception as exc:
            print(f"[sync] {type(exc).__name__}: {exc}", flush=True)
        await asyncio.sleep(delay)


async def renew_gmail_watch() -> None:
    """Renew Gmail push watch daily; Google watches expire after at most 7 days."""
    topic = os.getenv("GMAIL_PUBSUB_TOPIC", "").strip()
    if not topic or time.time() - float(kv_get("gmail_watch_renewed", "0") or 0) < 24 * 3600:
        return
    token = await get_access_token()
    async with httpx.AsyncClient(timeout=20) as http:
        r = await http.post("https://gmail.googleapis.com/gmail/v1/users/me/watch",
            headers={"Authorization": f"Bearer {token}"},
            json={"topicName": topic, "labelIds": ["INBOX"], "labelFilterBehavior": "INCLUDE"})
    if r.status_code in (401, 403):
        raise HTTPException(status_code=403, detail="Gmail push watch permission failed. Reconnect Google or check the Pub/Sub topic.")
    r.raise_for_status()
    kv_set("gmail_watch_renewed", str(time.time()))
    audit("gmail.watch.renewed", "Gmail push notification watch renewed")


# ───────────────────────── REST ─────────────────────────
class ReplyIn(BaseModel):
    text: str


@router.post("/emails/sync")
async def emails_sync():
    return await sync_once()


@router.get("/emails")
async def list_emails(limit: int = Query(default=50, ge=1, le=100), q: str | None = None,
                      page_token: str | None = None):
    result = await gmail_api.list_page(limit, q, page_token)
    contacts = _contacts_by_email()
    for e in result["emails"]:
        c = contacts.get(e["address"])
        e["category"] = c["category"] if c else "Unknown"
    return result


@router.get("/emails/{gid}")
async def read_email(gid: str):
    m = await gmail_api.fetch_message(gid)
    m["body"] = m["body"][:30000]
    with get_conn() as conn:
        insight = conn.execute("SELECT summary, meeting_request FROM processed_emails WHERE gmail_id = %s", (gid,)).fetchone()
    return {**{k: m[k] for k in ("id", "sender", "address", "reply_to", "subject", "date", "body", "attachments")},
            "summary": insight["summary"] if insight else "", "meeting_request": insight["meeting_request"] if insight else False}


@router.post("/emails/{gid}/reply")
async def reply_email(gid: str, r: ReplyIn):
    if not r.text.strip():
        raise HTTPException(status_code=400, detail="Reply text is empty.")
    sent = await gmail_api.send_reply(gid, r.text.strip())
    audit("reply.sent", f"to {sent['to']} · {sent['subject']}", actor="web")
    return sent


@router.get("/activity")
def activity(limit: int = 20):
    try:
        with get_conn() as conn:
            rows = conn.execute(
                "SELECT gmail_id, sender, address, subject, action, category, summary, meeting_request, created_at FROM processed_emails "
                "WHERE action NOT IN ('', 'baseline') ORDER BY created_at DESC LIMIT %s", (min(limit, 100),)).fetchall()
        return {"activity": rows}
    except psycopg.Error:
        raise HTTPException(status_code=503, detail="Database unavailable.")


@router.get("/attachments")
def list_attachments():
    try:
        with get_conn() as conn:
            rows = conn.execute(
                "SELECT id, gmail_id, sender, filename, size, created_at FROM attachments ORDER BY id DESC LIMIT 200").fetchall()
        return {"attachments": rows}
    except psycopg.Error:
        raise HTTPException(status_code=503, detail="Database unavailable.")


@router.get("/attachments/{att_id}/file")
def download_attachment(att_id: int):
    with get_conn() as conn:
        row = conn.execute("SELECT path, filename FROM attachments WHERE id = %s", (att_id,)).fetchone()
    if not row or not Path(row["path"]).is_file():
        raise HTTPException(status_code=404, detail="File not found.")
    return FileResponse(row["path"], filename=row["filename"])


@router.post("/gmail/push")
async def gmail_push(payload: dict, key: str = Query(default="")):
    """Google Pub/Sub push receiver. Configure the subscription header secret separately.

    Gmail notifications contain only mailbox/history metadata; actual messages are
    fetched through the normal authorized Gmail API. Polling remains the fallback.
    """
    expected = os.getenv("GMAIL_PUSH_SECRET", "").strip()
    if not expected or not __import__("hmac").compare_digest(key, expected):
        raise HTTPException(status_code=401, detail="Unauthorized")
    try:
        import base64, json
        msg = payload.get("message", {})
        data = json.loads(base64.b64decode(msg.get("data", "")).decode("utf-8"))
        email = data.get("emailAddress", "")
        if email and os.getenv("GMAIL_ACCOUNT", "") and email.lower() != os.getenv("GMAIL_ACCOUNT", "").lower():
            raise HTTPException(status_code=403, detail="Mailbox mismatch")
        result = await sync_once()
        return {"accepted": True, "busy": result.get("busy", False), "new": result.get("new", 0)}
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid Pub/Sub notification")
