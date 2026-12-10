import asyncio
import json
import re
import time
from datetime import datetime, timedelta

from fastapi import HTTPException

from app import gmail_api, proposals, tg
from app.db import audit, get_conn, get_settings, kv_get, kv_set, save_settings
from app.gmail_sync import _contacts_by_email, sync_once
from app.meetings_api import cancel_meeting, conflicts_at, next_slots, schedule
from app.scheduler import build_digest
from app.timeparse import guess_start, now_local, parse_when

FMT = "%a %d %b, %H:%M"
TS = "%Y%m%d%H%M"
MAX_FILE = 20_000_000
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
CAT = {"V": "VIP", "I": "Important", "R": "Regular"}

HELP = (
    "🤖 FlowPilot — what I can do\n\n"
    "Every email alert has buttons: 📖 Full email · 📎 Files · ✉️ Reply · 📅 Schedule.\n\n"
    "Commands\n"
    "/inbox — latest emails\n"
    "/search <text> — search your inbox\n"
    "/today — today's meetings\n"
    "/week — next 7 days\n"
    "/meet <title> | <when> | <email> — book a meeting\n"
    "    e.g. /meet Project sync | tomorrow 3pm | john@acme.com\n"
    "/pending — meetings waiting for your approval\n"
    "/vip <email> — save a VIP contact\n"
    "/important <email> — save an Important contact\n"
    "/pause · /resume — turn auto-scheduling off / on\n"
    "/sync — check Gmail now\n"
    "/digest — send today's digest\n"
    "/status — system status\n"
    "/cancel — cancel what I'm waiting for"
)


# ───────────────────────── small state helpers ─────────────────────────
def _put(key: str, obj: dict | None) -> None:
    kv_set(key, json.dumps({**obj, "ts": time.time()}) if obj else "")


def _get(key: str, ttl: int) -> dict | None:
    raw = kv_get(key, "")
    if not raw:
        return None
    try:
        obj = json.loads(raw)
    except ValueError:
        return None
    return obj if time.time() - obj.get("ts", 0) < ttl else None


def _trim_quoted(body: str) -> str:
    cut = re.search(r"\n\s*On .{5,200}wrote:\s*\n", body)
    if cut:
        body = body[:cut.start()]
    lines = [ln for ln in body.splitlines() if not ln.lstrip().startswith(">")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def _meet_line(r: dict, with_day: bool = False) -> str:
    day = f"{r['start_at']:%a %d %b} " if with_day else ""
    who = f" · {r['attendee']}" if r["attendee"] else ""
    return f"• {day}{r['start_at']:%H:%M} {r['title']}{who}"


def _upsert_contact(email: str, category: str, name: str = "") -> None:
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO contacts (name, email, category) VALUES (%s, %s, %s) "
            "ON CONFLICT (email) DO UPDATE SET category = EXCLUDED.category",
            (name or email.split("@")[0], email.lower(), category))
    audit("contact.saved", f"{email} → {category}", actor="telegram")


# ───────────────────────── commands ─────────────────────────
async def _email_card(e: dict, category: str) -> None:
    mark = {"VIP": "⭐", "Important": "🔹", "Unknown": "❓"}.get(category, "📧")
    dot = "🔵 " if e["unread"] else ""
    await tg.send(f"{dot}{mark} {e['sender']}\n📌 {e['subject']}\n{e['preview'][:200]}", tg.email_buttons(e["id"]))


async def cmd_list(query: str | None) -> None:
    items = await gmail_api.list_recent(5, query)
    if not items:
        await tg.send("No emails found.")
        return
    contacts = _contacts_by_email()
    for e in items:
        c = contacts.get(e["address"])
        await _email_card(e, c["category"] if c else "Unknown")


async def cmd_meetings(days: int, title: str) -> None:
    day0 = now_local().replace(hour=0, minute=0, second=0, microsecond=0)
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT id, title, attendee, start_at FROM meetings WHERE start_at >= %s AND start_at < %s "
            "AND status <> 'Cancelled' ORDER BY start_at", (day0, day0 + timedelta(days=days))).fetchall()
    if not rows:
        await tg.send(f"📅 {title}: nothing scheduled.")
        return
    shown = rows[:25]
    buttons = [[(f"Cancel: {r['title'][:36]}", f"mc:{r['id']}")] for r in shown]
    await tg.send(f"📅 {title} ({len(rows)})\n" + "\n".join(_meet_line(r, days > 1) for r in shown), buttons)


async def cmd_pending() -> None:
    with get_conn() as conn:
        rows = conn.execute("SELECT id, title, attendee, start_at, duration_minutes, gmail_id FROM proposals "
                            "WHERE status = 'pending' ORDER BY id DESC LIMIT 10").fetchall()
    if not rows:
        await tg.send("✅ Nothing waiting for approval.")
        return
    for r in rows:
        await tg.send(f"📅 Proposal #{r['id']}\n{r['title']}\nWith: {r['attendee']}\nWhen: {r['start_at']:{FMT}} ({r['duration_minutes']} min)",
                      [[("✅ Approve", f"pa:{r['id']}"), ("❌ Reject", f"pr:{r['id']}")],
                       [("🔄 Other times", f"pt:{r['id']}"), ("📖 Read email", f"full:{r['gmail_id']}")]])


async def cmd_status() -> None:
    cfg = get_settings()
    from app.db import check_db
    from app.google_auth import granted_scopes
    scope = granted_scopes()
    with get_conn() as conn:
        pending = conn.execute("SELECT count(*) AS n FROM proposals WHERE status = 'pending'").fetchone()["n"]
        nxt = conn.execute("SELECT title, start_at FROM meetings WHERE start_at > %s AND status <> 'Cancelled' "
                           "ORDER BY start_at LIMIT 1", (now_local(),)).fetchone()
    lines = [
        "📊 FlowPilot status",
        f"Database: {'✅' if check_db() else '❌'}",
        f"Gmail: {'✅' if 'gmail' in scope else '❌'}   Send: {'✅' if 'gmail.send' in scope else '❌ (reconnect Google)'}",
        f"Calendar: {'✅' if 'calendar' in scope else '❌'}",
        f"Auto-schedule: {'ON' if cfg['auto_schedule_enabled'] else 'OFF'} · approval {'required' if cfg['require_approval'] else 'not required'}",
        f"Pending approvals: {pending}",
        f"Next meeting: {nxt['start_at']:{FMT}} — {nxt['title']}" if nxt else "Next meeting: none",
    ]
    await tg.send("\n".join(lines))


async def cmd_meet(arg: str) -> None:
    parts = [p.strip() for p in arg.split("|")]
    if len(parts) < 2 or not parts[0]:
        await tg.send("Usage: /meet <title> | <when> | <email (optional)>\nExample: /meet Project sync | tomorrow 3pm | john@acme.com")
        return
    cfg = get_settings()
    start, found = parse_when(parts[1], cfg["default_time"])
    if not found:
        await tg.send("I couldn't read that time. Try “tomorrow 3pm”, “friday 14:30” or “2026-12-10 11:00”.")
        return
    attendee = parts[2] if len(parts) > 2 and EMAIL_RE.match(parts[2]) else ""
    minutes = cfg["duration_minutes"]
    clash = await conflicts_at(start, minutes, cfg["buffer_minutes"]) if cfg["check_conflicts"] else []
    _put("tg_draft", {"type": "meet", "title": parts[0][:120], "attendee": attendee,
                      "start": start.strftime(TS), "minutes": minutes})
    note = f"\n⚠ Clashes with “{clash[0]}”" if clash else ""
    await tg.send(f"📅 Book this meeting?\n{parts[0]}\nWhen: {start:{FMT}} ({minutes} min)\nWith: {attendee or '—'}{note}",
                  [[("✅ Book it", "dr:ok"), ("✖ Cancel", "dr:no")]])


async def cmd_contact(email: str, category: str) -> None:
    email = email.strip().lower()
    if not EMAIL_RE.match(email):
        await tg.send(f"Usage: /{category.lower()} name@example.com")
        return
    _upsert_contact(email, category)
    await tg.send(f"✅ {email} saved as {category}.")


async def on_command(text: str) -> None:
    cmd, _, arg = text.partition(" ")
    cmd = cmd.split("@")[0].lower()
    arg = arg.strip()
    if cmd in ("/start", "/help"):
        await tg.send(HELP)
    elif cmd == "/inbox":
        await cmd_list(None)
    elif cmd == "/search":
        await cmd_list(arg) if arg else await tg.send("Usage: /search <text>")
    elif cmd == "/today":
        await cmd_meetings(1, "Today")
    elif cmd == "/week":
        await cmd_meetings(7, "Next 7 days")
    elif cmd == "/meet":
        await cmd_meet(arg)
    elif cmd == "/pending":
        await cmd_pending()
    elif cmd == "/vip":
        await cmd_contact(arg, "VIP")
    elif cmd == "/important":
        await cmd_contact(arg, "Important")
    elif cmd == "/pause":
        save_settings({"auto_schedule_enabled": False})
        audit("auto.paused", "", actor="telegram")
        await tg.send("⏸ Auto-scheduling is OFF. Send /resume to turn it back on.")
    elif cmd == "/resume":
        save_settings({"auto_schedule_enabled": True})
        audit("auto.resumed", "", actor="telegram")
        await tg.send("▶️ Auto-scheduling is ON.")
    elif cmd == "/sync":
        r = await sync_once()
        await tg.send("⏳ A sync is already running." if r.get("busy") else
                      f"🔄 Checked {r['checked']} · new {r['new']} · alerts {r['alerts']} · proposals {r['proposals']} · booked {r['scheduled']}")
    elif cmd == "/digest":
        await tg.send(await build_digest())
    elif cmd == "/status":
        await cmd_status()
    elif cmd == "/cancel":
        _put("tg_state", None)
        _put("tg_draft", None)
        await tg.send("Cancelled.")
    else:
        await tg.send("Unknown command. Send /help.")


# ───────────────────────── free text (replies / typed times) ─────────────────────────
async def on_text(text: str) -> None:
    state = _get("tg_state", 600)
    if not state:
        await tg.send("Send /help to see what I can do, or use the buttons on an email alert.")
        return
    cfg = get_settings()
    gid = state["gid"]
    if state["mode"] == "reply":
        body = text if not cfg["reply_signature"] else f"{text}\n\n{cfg['reply_signature']}"
        await _show_reply_preview(gid, body)
    elif state["mode"] == "when":
        start, found = parse_when(text, cfg["default_time"])
        if not found:
            await tg.send("I couldn't read that. Try “tomorrow 3pm”, “friday 14:30” or “2026-12-10 11:00”. /cancel to stop.")
            return
        _put("tg_state", None)
        clash = await conflicts_at(start, cfg["duration_minutes"], cfg["buffer_minutes"]) if cfg["check_conflicts"] else []
        note = f"\n⚠ Clashes with “{clash[0]}”" if clash else ""
        await tg.send(f"📅 Book {start:{FMT}} ({cfg['duration_minutes']} min)?{note}",
                      [[("✅ Book it", f"sl:{gid}:{start.strftime(TS)}"), ("✖ Cancel", "dr:no")]])


async def _show_reply_preview(gid: str, body: str) -> None:
    m = await gmail_api.fetch_message(gid)
    subject = m["subject"] if m["subject"].lower().startswith("re:") else f"Re: {m['subject']}"
    _put("tg_draft", {"type": "reply", "gid": gid, "text": body})
    _put("tg_state", None)
    await tg.send(f"✉️ Reply preview\nTo: {m['reply_to']}\nSubject: {subject}\n\n{body}\n\nSend it?",
                  [[("✅ Send", "dr:ok"), ("✖ Cancel", "dr:no")]])


# ───────────────────────── buttons ─────────────────────────
async def on_callback(cb: dict) -> None:
    msg = cb.get("message") or {}
    if str(msg.get("chat", {}).get("id")) != tg.owner_chat():
        await tg.answer_cb(cb["id"], "Not authorised")
        return
    await tg.answer_cb(cb["id"])
    mid = msg.get("message_id")
    p = (cb.get("data") or "").split(":")
    act = p[0]
    cfg = get_settings()

    if act == "full":
        m = await gmail_api.fetch_message(p[1])
        body = _trim_quoted(m["body"]) or "(no text content)"
        await tg.send_chunks(f"📖 {m['subject']}\nFrom: {m['sender']} <{m['address']}>\nDate: {m['date']}\n\n{body}")
        await tg.send("What next?", tg.email_buttons(p[1], len(m["attachments"])))

    elif act == "files":
        m = await gmail_api.fetch_message(p[1])
        if not m["attachments"]:
            await tg.send("This email has no attachments.")
            return
        await tg.send(f"📎 Sending {min(len(m['attachments']), 10)} file(s)…")
        for a in m["attachments"][:10]:
            if a["size"] > MAX_FILE:
                await tg.send(f"⚠ {a['filename']} is too large for Telegram (over 20 MB).")
                continue
            data = await gmail_api.fetch_attachment(p[1], a["attachmentId"])
            if not await tg.send_document(a["filename"], data, caption=m["subject"]):
                await tg.send(f"⚠ Could not send {a['filename']}.")

    elif act == "reply":
        gid = p[1]
        rows = [[(t[:40], f"rt:{gid}:{i}")] for i, t in enumerate(cfg["reply_templates"][:6])]
        rows.append([("✍️ Write my own", f"rw:{gid}"), ("✖ Cancel", "dr:no")])
        await tg.send("✉️ Choose a quick reply, or write your own:", rows)

    elif act == "rt":
        tpl = cfg["reply_templates"]
        i = int(p[2])
        if i >= len(tpl):
            await tg.send("That template no longer exists.")
            return
        body = tpl[i] if not cfg["reply_signature"] else f"{tpl[i]}\n\n{cfg['reply_signature']}"
        await _show_reply_preview(p[1], body)

    elif act == "rw":
        _put("tg_state", {"mode": "reply", "gid": p[1]})
        await tg.send("✍️ Type your reply now (I'll show a preview before sending). /cancel to stop.")

    elif act == "sched":
        gid = p[1]
        m = await gmail_api.fetch_message(gid)
        preferred = guess_start(f"{m['subject']}\n{m['body'][:3000]}", cfg["default_time"])
        slots = await next_slots(preferred, cfg["duration_minutes"], cfg, 3)
        rows = [[(f"{s:{FMT}}", f"sl:{gid}:{s.strftime(TS)}")] for s in slots]
        rows.append([("⌨️ Type a time", f"st:{gid}"), ("✖ Cancel", "dr:no")])
        await tg.send(f"📅 Pick a time for “{m['subject'][:60]}” (free slots in your working hours):", rows)

    elif act == "st":
        _put("tg_state", {"mode": "when", "gid": p[1]})
        await tg.send("⌨️ Type when, e.g. “tomorrow 3pm”, “friday 14:30” or “2026-12-10 11:00”. /cancel to stop.")

    elif act == "sl":
        gid, start = p[1], datetime.strptime(p[2], TS)
        m = await gmail_api.fetch_message(gid)
        title = f"Meeting: {m['subject']}"[:120]
        if cfg["check_conflicts"]:
            clash = await conflicts_at(start, cfg["duration_minutes"], cfg["buffer_minutes"])
            if clash and len(p) < 4:
                await tg.send(f"⚠ {start:{FMT}} clashes with “{clash[0]}”. Book anyway?",
                              [[("✅ Book anyway", f"sl:{gid}:{p[2]}:f"), ("✖ Cancel", "dr:no")]])
                return
        done = await schedule(title, m["address"], start, cfg["duration_minutes"], "telegram", cfg["send_invites"])
        link = f"\n{done['gcal_link']}" if done.get("gcal_link") else ""
        warn = f"\n⚠ {done['warning']}" if done.get("warning") else ""
        await tg.send(f"✅ Booked: {title}\n{start:{FMT}} ({cfg['duration_minutes']} min) with {m['address']}{link}{warn}")

    elif act == "ct":
        m = await gmail_api.fetch_message(p[1])
        cat = CAT.get(p[2], "Regular")
        _upsert_contact(m["address"], cat, m["sender"])
        await tg.send(f"✅ {m['address']} saved as {cat}.")

    elif act == "pa":
        pid = int(p[1])
        try:
            done = await proposals.approve(pid)
        except HTTPException as exc:
            await tg.send(f"⚠ {exc.detail}", [[("🔄 Other times", f"pt:{pid}")]] if exc.status_code == 409 and "clash" in exc.detail else None)
            return
        link = f"\n{done['gcal_link']}" if done.get("gcal_link") else ""
        warn = f"\n⚠ {done['warning']}" if done.get("warning") else ""
        text = f"✅ Approved & booked\n{done['title']}\n{done['start_at']:{FMT}}{link}{warn}"
        await (tg.edit(mid, text) if mid else tg.send(text))

    elif act == "pr":
        ok = proposals.reject(int(p[1]))
        text = "❌ Proposal rejected." if ok else "This proposal was already handled."
        await (tg.edit(mid, text) if mid else tg.send(text))

    elif act == "mc":
        try:
            meeting_id = int(p[1])
            with get_conn() as conn:
                meeting = conn.execute("SELECT title, attendee, start_at, status FROM meetings WHERE id = %s", (meeting_id,)).fetchone()
            if not meeting or meeting["status"] == "Cancelled":
                await tg.send("That meeting was already cancelled or could not be found.")
                return
            await tg.send(f"Cancel this meeting?\n{meeting['title']}\n{meeting['start_at']:{FMT}} · {meeting['attendee'] or 'No attendee'}",
                          [[("Yes, cancel meeting", f"mcy:{meeting_id}"), ("Keep meeting", f"mcn:{meeting_id}")]])
        except (ValueError, IndexError):
            await tg.send("Invalid meeting reference. Run /today or /week again.")

    elif act == "mcy":
        try:
            meeting = await cancel_meeting(int(p[1]))
            text = f"✅ Meeting cancelled\n{meeting['title']}\n{meeting['start_at']:{FMT}}"
            await (tg.edit(mid, text) if mid else tg.send(text))
        except HTTPException as exc:
            await tg.send(f"⚠ Could not cancel the meeting: {exc.detail}")
        except (ValueError, IndexError):
            await tg.send("Invalid meeting reference. Run /today or /week again.")

    elif act == "mcn":
        await (tg.edit(mid, "Meeting kept; it has not been cancelled.") if mid else tg.send("Meeting kept; it has not been cancelled."))

    elif act == "pt":
        pid = int(p[1])
        slots = await proposals.alternatives(pid)
        if not slots:
            await tg.send("No free slots found in the next 14 days.")
            return
        rows = [[(f"{s:{FMT}}", f"pp:{pid}:{s.strftime(TS)}")] for s in slots]
        rows.append([("✖ Cancel", "dr:no")])
        await tg.send(f"🔄 Choose another time for proposal #{pid}:", rows)

    elif act == "pp":
        pid = int(p[1])
        try:
            done = await proposals.approve(pid, override=datetime.strptime(p[2], TS))
        except HTTPException as exc:
            await tg.send(f"⚠ {exc.detail}")
            return
        await tg.send(f"✅ Booked for {done['start_at']:{FMT}}\n{done['title']}")

    elif act == "dr":
        if p[1] == "no":
            _put("tg_draft", None)
            _put("tg_state", None)
            await (tg.edit(mid, "Cancelled.") if mid else tg.send("Cancelled."))
            return
        draft = _get("tg_draft", 1800)
        if not draft:
            await tg.send("That draft expired. Please start again.")
            return
        if draft["type"] == "reply":
            try:
                sent = await gmail_api.send_reply(draft["gid"], draft["text"])
            except HTTPException as exc:
                await tg.send(f"⚠ Could not send this reply: {exc.detail}\nYour preview is still saved. After reconnecting Google, tap Send again.")
                return
            _put("tg_draft", None)
            audit("reply.sent", f"to {sent['to']} · {sent['subject']}", actor="telegram")
            await (tg.edit(mid, f"✅ Reply sent to {sent['to']}\nSubject: {sent['subject']}") if mid else tg.send(f"✅ Reply sent to {sent['to']}"))
        elif draft["type"] == "meet":
            start = datetime.strptime(draft["start"], TS)
            done = await schedule(draft["title"], draft["attendee"], start, draft["minutes"], "telegram", cfg["send_invites"])
            _put("tg_draft", None)
            link = f"\n{done['gcal_link']}" if done.get("gcal_link") else ""
            warn = f"\n⚠ {done['warning']}" if done.get("warning") else ""
            await tg.send(f"✅ Booked: {draft['title']}\n{start:{FMT}}{link}{warn}")


# ───────────────────────── polling loop ─────────────────────────
async def handle(u: dict) -> None:
    if "callback_query" in u:
        await on_callback(u["callback_query"])
        return
    msg = u.get("message")
    if not msg or str(msg.get("chat", {}).get("id")) != tg.owner_chat():
        return  # silently ignore anyone who is not the owner
    text = (msg.get("text") or "").strip()
    if not text:
        return
    await (on_command(text) if text.startswith("/") else on_text(text))


async def bot_loop() -> None:
    await asyncio.sleep(5)
    offset = int(kv_get("tg_offset", "0") or 0)
    initialized = False
    while True:
      try:
        if not tg.is_configured():
            initialized = False
            await asyncio.sleep(5)
            continue
        if not initialized:
            print("[bot] Telegram credentials detected; starting polling", flush=True)
            await tg.call("deleteWebhook")
            await tg.call("setMyCommands", {"commands": [
        {"command": "inbox", "description": "Latest emails"},
        {"command": "today", "description": "Today's meetings"},
        {"command": "week", "description": "Next 7 days"},
        {"command": "meet", "description": "Book: title | when | email"},
        {"command": "pending", "description": "Meetings awaiting approval"},
        {"command": "search", "description": "Search your inbox"},
        {"command": "pause", "description": "Pause auto-scheduling"},
        {"command": "resume", "description": "Resume auto-scheduling"},
        {"command": "digest", "description": "Daily digest now"},
        {"command": "status", "description": "System status"},
        {"command": "help", "description": "All commands"},
            ]})
            initialized = True
        res = await tg.call("getUpdates", {"offset": offset, "timeout": 25,
                                               "allowed_updates": ["message", "callback_query"]}, timeout=40)
        if res is None:
            await asyncio.sleep(15)
            continue
        for u in res.get("result", []):
            offset = u["update_id"] + 1
            try:
                await handle(u)
            except HTTPException as exc:
                await tg.send(f"⚠ {exc.detail}")
            except Exception as exc:
                print(f"[bot] {type(exc).__name__}: {exc}", flush=True)
                await tg.send("⚠ Something went wrong. Please try again.")
            kv_set("tg_offset", str(offset))
      except asyncio.CancelledError:
        raise
      except Exception as exc:
        print(f"[bot] loop: {type(exc).__name__}: {exc}", flush=True)
        initialized = False
        await asyncio.sleep(10)
