from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import re

import httpx
import psycopg
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.db import audit, get_conn, get_settings
from app.google_auth import get_access_token
from app.timeparse import TZ_NAME, hm, now_local

router = APIRouter()
CAL = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class MeetingIn(BaseModel):
    title: str
    attendee: str = ""
    date: str  # YYYY-MM-DD
    time: str  # HH:MM
    duration_minutes: int = 30
    send_invite: bool = False
    force: bool = False


# ───────────────────────── availability ─────────────────────────
def _to_local(iso: str) -> datetime:
    d = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    return d.astimezone(ZoneInfo(TZ_NAME)).replace(tzinfo=None)


def within_working_hours(start: datetime, minutes: int, cfg: dict) -> bool:
    sh, sm = hm(cfg["work_start"])
    eh, em = hm(cfg["work_end"])
    day_start = start.replace(hour=sh, minute=sm, second=0, microsecond=0)
    day_end = start.replace(hour=eh, minute=em, second=0, microsecond=0)
    return start.weekday() < 5 and start >= day_start and start + timedelta(minutes=minutes) <= day_end


async def busy_intervals(window_start: datetime, window_end: datetime) -> list[tuple[datetime, datetime, str]]:
    """Busy periods from Google Calendar (if connected) plus meetings saved in the database."""
    out: dict[tuple[datetime, datetime], str] = {}
    try:
        access = await get_access_token()
        tz = ZoneInfo(TZ_NAME)
        params = {
            "timeMin": window_start.replace(tzinfo=tz).isoformat(),
            "timeMax": window_end.replace(tzinfo=tz).isoformat(),
            "singleEvents": "true", "orderBy": "startTime", "maxResults": 250,
        }
        async with httpx.AsyncClient(timeout=20) as http:
            r = await http.get(CAL, headers={"Authorization": f"Bearer {access}"}, params=params)
        if r.status_code == 200:
            for ev in r.json().get("items", []):
                if ev.get("status") == "cancelled" or ev.get("transparency") == "transparent":
                    continue
                s, e = ev.get("start", {}).get("dateTime"), ev.get("end", {}).get("dateTime")
                if s and e:  # all-day events do not block time slots
                    out[(_to_local(s), _to_local(e))] = ev.get("summary", "Busy")
    except Exception:
        pass
    try:
        with get_conn() as conn:
            rows = conn.execute(
                "SELECT title, start_at, duration_minutes FROM meetings "
                "WHERE status <> 'Cancelled' AND start_at < %s AND start_at + make_interval(mins => duration_minutes) > %s",
                (window_end, window_start)).fetchall()
        for r in rows:
            s = r["start_at"]
            out.setdefault((s, s + timedelta(minutes=r["duration_minutes"])), r["title"])
    except psycopg.Error:
        pass
    return [(s, e, t) for (s, e), t in sorted(out.items())]


async def conflicts_at(start: datetime, minutes: int, buffer: int = 0) -> list[str]:
    end = start + timedelta(minutes=minutes)
    buf = timedelta(minutes=buffer)
    busy = await busy_intervals(start - timedelta(hours=4), end + timedelta(hours=4))
    return [t for s, e, t in busy if start < e + buf and end + buf > s]


async def next_slots(start_from: datetime, minutes: int, cfg: dict, n: int = 3) -> list[datetime]:
    """Next free slots inside working hours (weekdays), respecting buffers."""
    wsh, wsm = hm(cfg["work_start"])
    weh, wem = hm(cfg["work_end"])
    buf = timedelta(minutes=cfg["buffer_minutes"])
    dur = timedelta(minutes=minutes)
    horizon = start_from + timedelta(days=14)
    busy = await busy_intervals(start_from - timedelta(hours=4), horizon)
    slots: list[datetime] = []
    t = start_from.replace(second=0, microsecond=0)
    for _ in range(3000):
        if len(slots) >= n or t >= horizon:
            break
        day_start = t.replace(hour=wsh, minute=wsm)
        day_end = t.replace(hour=weh, minute=wem)
        if t.weekday() >= 5 or t + dur > day_end:
            t = (t + timedelta(days=1)).replace(hour=wsh, minute=wsm)
            continue
        if t < day_start:
            t = day_start
            continue
        if any(t < e + buf and t + dur + buf > s for s, e, _ in busy):
            t += timedelta(minutes=30)
            continue
        slots.append(t)
        t += timedelta(hours=2)
    return slots


async def pick_slot(preferred: datetime, minutes: int, cfg: dict) -> tuple[datetime | None, str]:
    """Use the requested time when it is free; otherwise the next free slot. Returns (start, note)."""
    if not within_working_hours(preferred, minutes, cfg):
        slots = await next_slots(preferred, minutes, cfg, 1)
        if not slots:
            return None, "No free working-hours slot found in the next 14 days."
        return slots[0], f"Requested {preferred:%a %d %b %H:%M} is outside working hours; a free working-hours slot was chosen."
    if not cfg["check_conflicts"]:
        return preferred, ""
    clash = await conflicts_at(preferred, minutes, cfg["buffer_minutes"])
    if not clash:
        return preferred, ""
    slots = await next_slots(preferred, minutes, cfg, 1)
    if not slots:
        return None, f"No free slot found in the next 14 days (requested time clashes with “{clash[0]}”)."
    return slots[0], f"Requested {preferred:%a %d %b %H:%M} clashes with “{clash[0]}”, so the next free slot was chosen."


# ───────────────────────── calendar writes ─────────────────────────
async def create_event(title: str, attendee: str, start: datetime, minutes: int, send_invite: bool) -> dict:
    access = await get_access_token()
    end = start + timedelta(minutes=minutes)
    body: dict = {
        "summary": title,
        "start": {"dateTime": start.isoformat(), "timeZone": TZ_NAME},
        "end": {"dateTime": end.isoformat(), "timeZone": TZ_NAME},
    }
    if EMAIL_RE.match(attendee or ""):
        body["attendees"] = [{"email": attendee}]
    async with httpx.AsyncClient(timeout=20) as http:
        r = await http.post(CAL, headers={"Authorization": f"Bearer {access}"},
                            params={"sendUpdates": "all" if send_invite else "none"}, json=body)
    if r.status_code in (401, 403):
        raise HTTPException(status_code=403, detail="Calendar permission missing. Connect Google again and allow Calendar.")
    if r.status_code not in (200, 201):
        raise HTTPException(status_code=502, detail=f"Calendar API error {r.status_code}")
    data = r.json()
    return {"id": data.get("id"), "link": data.get("htmlLink")}


async def schedule(title: str, attendee: str, start: datetime, minutes: int, source: str, send_invite: bool = False) -> dict:
    """Create the calendar event (if Google is connected) and save the meeting in the database."""
    if not within_working_hours(start, minutes, get_settings()):
        raise HTTPException(status_code=409, detail="Meeting must be on a weekday and inside configured working hours.")
    gcal, warning = None, None
    try:
        gcal = await create_event(title, attendee, start, minutes, send_invite)
    except HTTPException as exc:
        warning = exc.detail
    status = "Scheduled" if gcal else "Local only"
    try:
        with get_conn() as conn:
            row = conn.execute(
                "INSERT INTO meetings (title, attendee, start_at, duration_minutes, status, source, gcal_id, gcal_link) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s) "
                "RETURNING id, title, attendee, start_at, duration_minutes, status, source, gcal_link",
                (title, attendee, start, minutes, status, source,
                 gcal["id"] if gcal else None, gcal["link"] if gcal else None)).fetchone()
    except psycopg.Error:
        raise HTTPException(status_code=503, detail="Database unavailable.")
    audit("meeting.created", f"{title} @ {start:%Y-%m-%d %H:%M} ({source})")
    row["warning"] = warning
    return row


# ───────────────────────── REST ─────────────────────────
@router.get("/meetings")
def list_meetings():
    try:
        with get_conn() as conn:
            rows = conn.execute(
                "SELECT id, title, attendee, start_at, duration_minutes, status, source, gcal_link "
                "FROM meetings WHERE status <> 'Cancelled' ORDER BY start_at").fetchall()
        return {"meetings": rows}
    except psycopg.Error:
        raise HTTPException(status_code=503, detail="Database unavailable.")


@router.get("/meetings/slots")
async def free_slots(minutes: int = 30, n: int = 5):
    cfg = get_settings()
    start = now_local() + timedelta(hours=1)
    slots = await next_slots(start, max(5, min(minutes, 480)), cfg, max(1, min(n, 10)))
    return {"slots": [s.isoformat() for s in slots]}


@router.post("/meetings")
async def create_meeting(m: MeetingIn):
    try:
        start = datetime.strptime(f"{m.date} {m.time}", "%Y-%m-%d %H:%M")
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid date or time.")
    if not m.title.strip():
        raise HTTPException(status_code=400, detail="Title is required.")
    minutes = max(5, min(m.duration_minutes, 480))
    cfg = get_settings()
    if cfg["check_conflicts"] and not m.force:
        clash = await conflicts_at(start, minutes, cfg["buffer_minutes"])
        if clash:
            raise HTTPException(status_code=409, detail=f"Clashes with “{clash[0]}”. Pick another time or tick “Book anyway”.")
    return await schedule(m.title.strip(), m.attendee.strip(), start, minutes, "manual", m.send_invite)


async def cancel_meeting(meeting_id: int) -> dict:
    try:
        with get_conn() as conn:
            row = conn.execute("SELECT id, gcal_id, title, start_at, attendee, status FROM meetings WHERE id = %s", (meeting_id,)).fetchone()
    except psycopg.Error:
        raise HTTPException(status_code=503, detail="Database unavailable.")
    if not row:
        raise HTTPException(status_code=404, detail="Meeting not found.")
    if row["status"] == "Cancelled":
        return row
    if row.get("gcal_id"):
        try:
            access = await get_access_token()
            async with httpx.AsyncClient(timeout=20) as http:
                r = await http.delete(f"{CAL}/{row['gcal_id']}", headers={"Authorization": f"Bearer {access}"})
            if r.status_code in (401, 403):
                raise HTTPException(status_code=403, detail="Google Calendar permission is missing; reconnect Google before cancelling this calendar event.")
            if r.status_code not in (200, 204, 404):
                raise HTTPException(status_code=502, detail=f"Google Calendar cancellation failed ({r.status_code}); meeting was not marked cancelled.")
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"Could not reach Google Calendar; meeting was not marked cancelled ({type(exc).__name__}).")
    try:
        with get_conn() as conn:
            updated = conn.execute("UPDATE meetings SET status = 'Cancelled' WHERE id = %s RETURNING id, title, start_at, attendee, status", (meeting_id,)).fetchone()
    except psycopg.Error:
        raise HTTPException(status_code=503, detail="Calendar event was cancelled, but the database update failed. Refresh the meetings list.")
    audit("meeting.cancelled", f"{row['title']} @ {row['start_at']:%Y-%m-%d %H:%M}")
    return updated


@router.delete("/meetings/{meeting_id}")
async def delete_meeting(meeting_id: int):
    await cancel_meeting(meeting_id)
    return {"deleted": True, "cancelled": True}
