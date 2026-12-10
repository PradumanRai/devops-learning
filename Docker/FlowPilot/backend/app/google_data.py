import asyncio
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import httpx
from fastapi import APIRouter, HTTPException, Query

from app.db import get_conn
from app.google_auth import get_access_token

router = APIRouter()
PEOPLE = "https://people.googleapis.com/v1/people/me/connections"
CALENDAR_LIST = "https://www.googleapis.com/calendar/v3/users/me/calendarList"
CALENDAR = "https://www.googleapis.com/calendar/v3/calendars"


def _raise_provider_error(response: httpx.Response, service: str) -> None:
    if response.status_code in (401, 403):
        raise HTTPException(status_code=403, detail=f"Google {service} access is missing. Reconnect Google and approve the requested permissions.")
    if response.status_code >= 400:
        raise HTTPException(status_code=502, detail=f"Google {service} request failed ({response.status_code}).")


@router.post("/google/contacts/sync")
async def sync_google_contacts():
    token = await get_access_token()
    headers = {"Authorization": f"Bearer {token}"}
    page_token = None
    seen: dict[str, str] = {}
    async with httpx.AsyncClient(timeout=30) as http:
        while True:
            params = {"pageSize": 1000, "personFields": "names,emailAddresses"}
            if page_token:
                params["pageToken"] = page_token
            response = await http.get(PEOPLE, headers=headers, params=params)
            _raise_provider_error(response, "Contacts")
            data = response.json()
            for person in data.get("connections", []):
                names = person.get("names", [])
                name = next((n.get("displayName", "") for n in names if n.get("displayName")), "")
                for item in person.get("emailAddresses", []):
                    email = (item.get("value") or "").strip().lower()
                    if email and "@" in email:
                        seen.setdefault(email, name or email.split("@", 1)[0])
            page_token = data.get("nextPageToken")
            if not page_token:
                break

    if not seen:
        return {"synced": 0, "contacts": []}
    with get_conn() as conn:
        for email, name in seen.items():
            conn.execute(
                "INSERT INTO contacts (name, email, category, auto_schedule) VALUES (%s, %s, 'Regular', FALSE) "
                "ON CONFLICT (email) DO UPDATE SET name = CASE WHEN EXCLUDED.name <> '' THEN EXCLUDED.name ELSE contacts.name END",
                (name, email),
            )
        contacts = conn.execute("SELECT id, name, email, category, auto_schedule FROM contacts ORDER BY id").fetchall()
    return {"synced": len(seen), "contacts": contacts}


async def _get_calendars(http: httpx.AsyncClient, headers: dict) -> list[dict]:
    calendars: list[dict] = []
    page_token = None
    while True:
        params = {"maxResults": 250}
        if page_token:
            params["pageToken"] = page_token
        response = await http.get(CALENDAR_LIST, headers=headers, params=params)
        _raise_provider_error(response, "Calendar list")
        data = response.json()
        calendars.extend(data.get("items", []))
        page_token = data.get("nextPageToken")
        if not page_token:
            return calendars


async def _calendar_events(http: httpx.AsyncClient, headers: dict, calendar: dict,
                           time_min: str, time_max: str, semaphore: asyncio.Semaphore) -> list[dict]:
    events: list[dict] = []
    page_token = None
    calendar_id = calendar.get("id", "")
    async with semaphore:
        while True:
            params = {"maxResults": 2500, "singleEvents": "true", "orderBy": "startTime",
                      "timeMin": time_min, "timeMax": time_max}
            if page_token:
                params["pageToken"] = page_token
            response = await http.get(f"{CALENDAR}/{quote(calendar_id, safe='')}/events", headers=headers, params=params)
            _raise_provider_error(response, "Calendar events")
            data = response.json()
            for event in data.get("items", []):
                if event.get("status") == "cancelled":
                    continue
                start = event.get("start", {}).get("dateTime") or event.get("start", {}).get("date", "")
                end = event.get("end", {}).get("dateTime") or event.get("end", {}).get("date", "")
                events.append({
                    "id": event.get("id", ""), "calendar_id": calendar_id,
                    "calendar_name": calendar.get("summary", "Calendar"),
                    "title": event.get("summary", "(untitled event)"), "start_at": start, "end_at": end,
                    "all_day": "date" in event.get("start", {}),
                    "location": event.get("location", ""), "link": event.get("htmlLink", ""),
                    "status": event.get("status", "confirmed"),
                })
            page_token = data.get("nextPageToken")
            if not page_token:
                return events


@router.get("/google/calendars/events")
async def google_calendar_events(days: int = Query(default=180, ge=1, le=365)):
    """Return every accessible calendar plus events in the recent/predictable date window."""
    token = await get_access_token()
    headers = {"Authorization": f"Bearer {token}"}
    now = datetime.now(timezone.utc)
    time_min = (now - timedelta(days=14)).isoformat()
    time_max = (now + timedelta(days=days)).isoformat()
    async with httpx.AsyncClient(timeout=45) as http:
        calendars = await _get_calendars(http, headers)
        semaphore = asyncio.Semaphore(5)
        groups = await asyncio.gather(*[
            _calendar_events(http, headers, cal, time_min, time_max, semaphore)
            for cal in calendars if cal.get("id")
        ])
    events = sorted((event for group in groups for event in group), key=lambda e: e["start_at"])
    visible_calendars = [{"id": c.get("id", ""), "name": c.get("summary", "Calendar"),
                          "primary": bool(c.get("primary")), "access_role": c.get("accessRole", "reader"),
                          "color": c.get("backgroundColor", "")} for c in calendars]
    return {"calendars": visible_calendars, "events": events, "range_days": days}
