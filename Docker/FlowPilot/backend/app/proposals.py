from datetime import datetime, timedelta

import psycopg
from fastapi import APIRouter, HTTPException

from app import tg
from app.db import audit, get_conn, get_settings
from app.meetings_api import conflicts_at, next_slots, schedule
from app.timeparse import now_local

router = APIRouter()
FMT = "%a %d %b, %H:%M"


async def create(gid: str, title: str, attendee: str, start: datetime, minutes: int,
                 sender: str, subject: str, note: str = "") -> int:
    """Store a meeting proposal and ask the owner on Telegram to approve it."""
    with get_conn() as conn:
        pid = conn.execute(
            "INSERT INTO proposals (gmail_id, title, attendee, start_at, duration_minutes) "
            "VALUES (%s, %s, %s, %s, %s) RETURNING id",
            (gid, title, attendee, start, minutes)).fetchone()["id"]
    text = (f"📅 Meeting proposal #{pid}\n"
            f"With: {sender} <{attendee}>\n"
            f"Re: {subject}\n"
            f"When: {start:{FMT}} ({minutes} min)")
    if note:
        text += f"\n⚠ {note}"
    await tg.send(text, [
        [("✅ Approve", f"pa:{pid}"), ("❌ Reject", f"pr:{pid}")],
        [("🔄 Other times", f"pt:{pid}"), ("📖 Read email", f"full:{gid}")],
    ])
    audit("proposal.created", f"#{pid} {title} @ {start:%Y-%m-%d %H:%M}")
    return pid


def _revert(pid: int) -> None:
    with get_conn() as conn:
        conn.execute("UPDATE proposals SET status = 'pending' WHERE id = %s AND status = 'approved'", (pid,))


async def approve(pid: int, override: datetime | None = None, force: bool = False) -> dict:
    """Atomically claim a pending proposal, re-check the calendar, then book it."""
    with get_conn() as conn:
        row = conn.execute(
            "UPDATE proposals SET status = 'approved' WHERE id = %s AND status = 'pending' RETURNING *",
            (pid,)).fetchone()
    if not row:
        raise HTTPException(status_code=409, detail="This proposal was already handled (or does not exist).")
    start = override or row["start_at"]
    cfg = get_settings()
    try:
        if cfg["check_conflicts"] and not force:
            clash = await conflicts_at(start, row["duration_minutes"], cfg["buffer_minutes"])
            if clash:
                _revert(pid)
                raise HTTPException(status_code=409, detail=f"That time now clashes with “{clash[0]}”. Choose another time.")
        meeting = await schedule(row["title"], row["attendee"], start, row["duration_minutes"],
                                 "approved", cfg["send_invites"])
    except HTTPException:
        _revert(pid)
        raise
    except Exception:
        _revert(pid)
        raise HTTPException(status_code=500, detail="Could not book the meeting.")
    with get_conn() as conn:
        conn.execute("UPDATE proposals SET start_at = %s WHERE id = %s", (start, pid))
    audit("proposal.approved", f"#{pid} {row['title']}")
    return meeting


def reject(pid: int) -> bool:
    with get_conn() as conn:
        row = conn.execute(
            "UPDATE proposals SET status = 'rejected' WHERE id = %s AND status = 'pending' RETURNING id", (pid,)).fetchone()
    if row:
        audit("proposal.rejected", f"#{pid}")
    return bool(row)


def get(pid: int) -> dict | None:
    with get_conn() as conn:
        return conn.execute("SELECT * FROM proposals WHERE id = %s", (pid,)).fetchone()


async def alternatives(pid: int, n: int = 3) -> list[datetime]:
    row = get(pid)
    if not row:
        return []
    cfg = get_settings()
    start_from = max(row["start_at"], now_local() + timedelta(hours=1))
    return await next_slots(start_from, row["duration_minutes"], cfg, n)


def expire_old() -> None:
    try:
        with get_conn() as conn:
            conn.execute("UPDATE proposals SET status = 'expired' WHERE status = 'pending' "
                         "AND created_at < now() - interval '3 days'")
    except psycopg.Error:
        pass


# ───────────────────────── REST (web app) ─────────────────────────
@router.get("/proposals")
def list_proposals():
    try:
        with get_conn() as conn:
            rows = conn.execute(
                "SELECT id, gmail_id, title, attendee, start_at, duration_minutes, status, created_at "
                "FROM proposals ORDER BY (status = 'pending') DESC, id DESC LIMIT 100").fetchall()
        return {"proposals": rows}
    except psycopg.Error:
        raise HTTPException(status_code=503, detail="Database unavailable.")


@router.post("/proposals/{pid}/approve")
async def approve_proposal(pid: int, force: bool = False):
    return await approve(pid, force=force)


@router.post("/proposals/{pid}/reject")
def reject_proposal(pid: int):
    if not reject(pid):
        raise HTTPException(status_code=409, detail="This proposal was already handled (or does not exist).")
    return {"rejected": True}
