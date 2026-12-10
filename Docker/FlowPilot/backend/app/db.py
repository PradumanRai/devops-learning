import os

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

_ready = False

DEFAULT_SETTINGS = {
    # scheduling
    "auto_schedule_enabled": False,
    "auto_schedule_categories": ["VIP", "Important"],
    "require_meeting_keywords": True,
    "require_approval": True,
    "check_conflicts": True,
    "default_time": "10:00",
    "duration_minutes": 30,
    "work_start": "09:00",
    "work_end": "18:00",
    "buffer_minutes": 10,
    "send_invites": False,
    # mail
    "extract_attachments": False,
    "poll_seconds": 120,
    # telegram
    "telegram_notify": True,
    "alert_unknown": True,
    "urgent_keywords": ["urgent", "asap", "immediately", "deadline", "overdue", "action required"],
    "forward_attachments": False,
    "daily_digest": True,
    "digest_time": "08:30",
    "reminders": True,
    "reminder_minutes": 15,
    "reply_templates": [
        "Thanks, received. I will get back to you shortly.",
        "Thank you. Let's set up a call. Please share your availability.",
        "I'm unavailable right now and will reply by end of day.",
    ],
    "reply_signature": "",
}

TIME_KEYS = ("default_time", "work_start", "work_end", "digest_time")

SCHEMA = """
CREATE TABLE IF NOT EXISTS contacts (
    id SERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    category TEXT NOT NULL DEFAULT 'Regular',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
ALTER TABLE contacts ADD COLUMN IF NOT EXISTS auto_schedule BOOLEAN NOT NULL DEFAULT FALSE;
CREATE TABLE IF NOT EXISTS meetings (
    id SERIAL PRIMARY KEY,
    title TEXT NOT NULL,
    attendee TEXT NOT NULL DEFAULT '',
    start_at TIMESTAMP NOT NULL,
    duration_minutes INT NOT NULL DEFAULT 30,
    status TEXT NOT NULL DEFAULT 'Scheduled',
    source TEXT NOT NULL DEFAULT 'manual',
    gcal_id TEXT,
    gcal_link TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
ALTER TABLE meetings ADD COLUMN IF NOT EXISTS reminded BOOLEAN NOT NULL DEFAULT FALSE;
CREATE TABLE IF NOT EXISTS processed_emails (
    gmail_id TEXT PRIMARY KEY,
    sender TEXT NOT NULL DEFAULT '',
    address TEXT NOT NULL DEFAULT '',
    subject TEXT NOT NULL DEFAULT '',
    action TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
ALTER TABLE processed_emails ADD COLUMN IF NOT EXISTS category TEXT NOT NULL DEFAULT '';
ALTER TABLE processed_emails ADD COLUMN IF NOT EXISTS summary TEXT NOT NULL DEFAULT '';
ALTER TABLE processed_emails ADD COLUMN IF NOT EXISTS meeting_request BOOLEAN NOT NULL DEFAULT FALSE;
CREATE TABLE IF NOT EXISTS attachments (
    id SERIAL PRIMARY KEY,
    gmail_id TEXT NOT NULL,
    sender TEXT NOT NULL DEFAULT '',
    filename TEXT NOT NULL,
    path TEXT NOT NULL,
    size INT NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value JSONB NOT NULL
);
CREATE TABLE IF NOT EXISTS kv (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_log (
    id SERIAL PRIMARY KEY,
    actor TEXT NOT NULL DEFAULT 'system',
    action TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS proposals (
    id SERIAL PRIMARY KEY,
    gmail_id TEXT NOT NULL,
    title TEXT NOT NULL,
    attendee TEXT NOT NULL DEFAULT '',
    start_at TIMESTAMP NOT NULL,
    duration_minutes INT NOT NULL DEFAULT 30,
    status TEXT NOT NULL DEFAULT 'pending',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
"""


def _url() -> str:
    url = os.getenv("DATABASE_URL", "")
    for prefix in ("postgresql+psycopg://", "postgresql+psycopg2://", "postgres://"):
        url = url.replace(prefix, "postgresql://")
    return url


def get_conn():
    global _ready
    conn = psycopg.connect(_url(), row_factory=dict_row, connect_timeout=5)
    if not _ready:
        # One lock + one statement at a time: the three background loops start together.
        conn.execute("SELECT pg_advisory_xact_lock(727201)")
        for stmt in SCHEMA.split(";"):
            if stmt.strip():
                conn.execute(stmt)
        conn.commit()
        _ready = True
    return conn


def check_db() -> bool:
    try:
        with psycopg.connect(_url(), connect_timeout=3) as conn:
            conn.execute("SELECT 1")
        return True
    except Exception:
        return False


# ---------- key/value + audit ----------
def kv_get(key: str, default: str | None = None) -> str | None:
    with get_conn() as conn:
        row = conn.execute("SELECT value FROM kv WHERE key = %s", (key,)).fetchone()
    return row["value"] if row else default


def kv_set(key: str, value: str) -> None:
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO kv (key, value) VALUES (%s, %s) ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value",
            (key, value),
        )


def audit(action: str, detail: str = "", actor: str = "system") -> None:
    try:
        with get_conn() as conn:
            conn.execute("INSERT INTO audit_log (actor, action, detail) VALUES (%s, %s, %s)",
                         (actor, action, detail[:500]))
    except Exception:
        pass


# ---------- settings ----------
def get_settings() -> dict:
    with get_conn() as conn:
        rows = conn.execute("SELECT key, value FROM settings").fetchall()
    merged = {k: (list(v) if isinstance(v, list) else v) for k, v in DEFAULT_SETTINGS.items()}
    for r in rows:
        if r["key"] in merged:
            merged[r["key"]] = r["value"]
    return merged


def _valid_time(v: str) -> bool:
    try:
        h, m = v.split(":")
        return 0 <= int(h) < 24 and 0 <= int(m) < 60
    except Exception:
        return False


def save_settings(patch: dict) -> dict:
    clean: dict = {}
    for key, value in patch.items():
        default = DEFAULT_SETTINGS.get(key)
        if default is None or not isinstance(value, type(default)):
            continue
        if isinstance(value, bool) and not isinstance(default, bool):
            continue
        if key in TIME_KEYS and not _valid_time(value):
            continue
        if key == "auto_schedule_categories":
            value = [v for v in value if v in ("VIP", "Important", "Regular")]
        elif isinstance(value, list):
            value = [str(v).strip()[:300] for v in value if str(v).strip()][:20]
        if key == "poll_seconds":
            value = max(30, min(int(value), 3600))
        if key == "duration_minutes":
            value = max(5, min(int(value), 480))
        if key == "buffer_minutes":
            value = max(0, min(int(value), 120))
        if key == "reminder_minutes":
            value = max(1, min(int(value), 240))
        if key == "reply_signature":
            value = value[:500]
        clean[key] = value
    with get_conn() as conn:
        for key, value in clean.items():
            conn.execute(
                "INSERT INTO settings (key, value) VALUES (%s, %s) "
                "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value",
                (key, Jsonb(value)),
            )
    return get_settings()
