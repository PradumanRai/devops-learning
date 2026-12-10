import os
import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

TZ_NAME = os.getenv("APP_TIMEZONE", "Asia/Kolkata")
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
MONTHS = {m: i + 1 for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}
_MON = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"


def now_local() -> datetime:
    return datetime.now(ZoneInfo(TZ_NAME)).replace(tzinfo=None)


def hm(value: str) -> tuple[int, int]:
    h, m = value.split(":")
    return int(h), int(m)


def next_business_day(d: date) -> date:
    d += timedelta(days=1)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


def _month_day(lower: str, now: datetime) -> date | None:
    m = re.search(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+{_MON}\b", lower)
    if m:
        day, mon = int(m.group(1)), MONTHS[m.group(2)[:3]]
    else:
        m = re.search(rf"\b{_MON}\s+(\d{{1,2}})(?:st|nd|rd|th)?\b", lower)
        if not m:
            return None
        mon, day = MONTHS[m.group(1)[:3]], int(m.group(2))
    for year in (now.year, now.year + 1):
        try:
            d = date(year, mon, day)
        except ValueError:
            return None
        if d >= now.date():
            return d
    return None


def parse_when(text: str, default_time: str = "10:00") -> tuple[datetime, bool]:
    """Best-effort date/time from free text. Returns (datetime, found_anything)."""
    now = now_local()
    lower = text.lower()
    day: date | None = None
    found = False

    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", text)
    if m:
        try:
            day = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            day = None
    if day is None:
        day = _month_day(lower, now)
    if day is None and "tomorrow" in lower:
        day = now.date() + timedelta(days=1)
    if day is None and re.search(r"\btoday\b", lower):
        day = now.date()
    if day is None:
        for i, name in enumerate(WEEKDAYS):
            if re.search(rf"\b{name}\b", lower):
                day = now.date() + timedelta(days=((i - now.weekday()) % 7 or 7))
                break
    found = day is not None

    hh, mm = hm(default_time)
    t = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", lower)
    if t:
        hh = int(t.group(1)) % 12 + (12 if t.group(3) == "pm" else 0)
        mm = int(t.group(2) or 0)
        found = True
    else:
        t = re.search(r"\b([01]?\d|2[0-3]):([0-5]\d)\b", lower)
        if t:
            hh, mm = int(t.group(1)), int(t.group(2))
            found = True
        elif re.search(r"\bnoon\b", lower):
            hh, mm, found = 12, 0, True

    if day is None:
        day = now.date() if found and (hh, mm) > (now.hour, now.minute) else next_business_day(now.date())
    start = datetime(day.year, day.month, day.day, hh, mm)
    if start <= now:
        nxt = next_business_day(now.date())
        start = datetime(nxt.year, nxt.month, nxt.day, hh, mm)
    return start, found


def guess_start(text: str, default_time: str) -> datetime:
    return parse_when(text, default_time)[0]
