import hmac
import json
import os
import secrets
import time
from pathlib import Path
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse

router = APIRouter()

SECRETS_DIR = Path(os.getenv("GOOGLE_SECRETS_DIR", Path(__file__).resolve().parents[2] / "secrets"))
CLIENT_FILE = Path(os.getenv("GOOGLE_CLIENT_FILE", SECRETS_DIR / "google-oauth-client.json"))
TOKEN_FILE = Path(os.getenv("GOOGLE_TOKEN_FILE", SECRETS_DIR / "google-token.json"))
STATE_FILE = SECRETS_DIR / "google-oauth-state.json"
REDIRECT_URI = os.getenv("GOOGLE_REDIRECT_URI", "http://localhost:9000/auth/google/callback")

SCOPES = [
    "openid",
    "https://www.googleapis.com/auth/userinfo.email",
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/calendar.events",
    "https://www.googleapis.com/auth/calendar.calendarlist.readonly",
    "https://www.googleapis.com/auth/contacts.readonly",
]
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"


def _client() -> tuple[str, str]:
    data = json.loads(CLIENT_FILE.read_text())["web"]
    return data["client_id"], data["client_secret"]


def _load_token() -> dict | None:
    if not TOKEN_FILE.exists():
        return None
    try:
        return json.loads(TOKEN_FILE.read_text())
    except Exception:
        return None


def _save_token(token: dict) -> None:
    TOKEN_FILE.write_text(json.dumps(token))
    os.chmod(TOKEN_FILE, 0o600)


def granted_scopes() -> str:
    return (_load_token() or {}).get("scope", "")


def _make_state() -> str:
    state = secrets.token_urlsafe(32)
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps({"state": state, "created_at": time.time()}))
    os.chmod(STATE_FILE, 0o600)
    return state


def _check_state(state: str) -> bool:
    try:
        stored = json.loads(STATE_FILE.read_text())
        age = time.time() - float(stored.get("created_at", 0))
        valid = hmac.compare_digest(str(stored.get("state", "")), state) and 0 <= age < 1800
        if valid or age >= 1800:
            STATE_FILE.unlink(missing_ok=True)
        return valid
    except Exception:
        return False


async def get_access_token() -> str:
    token = _load_token()
    if not token or not token.get("refresh_token"):
        raise HTTPException(status_code=401, detail="Google is not connected. Use Connect Google in Integrations.")
    if time.time() < token.get("expires_at", 0):
        return token["access_token"]

    client_id, client_secret = _client()
    async with httpx.AsyncClient(timeout=20) as http:
        r = await http.post(TOKEN_URL, data={
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": token["refresh_token"],
            "grant_type": "refresh_token",
        })
    if r.status_code != 200:
        raise HTTPException(status_code=401, detail="Google token refresh failed. Connect Google again.")
    fresh = r.json()
    token["access_token"] = fresh["access_token"]
    token["expires_at"] = time.time() + fresh.get("expires_in", 3600) - 60
    _save_token(token)
    return token["access_token"]


@router.get("/auth/google/url")
def google_login_url():
    """Returns the Google consent URL (the app opens it in a new tab)."""
    client_id, _ = _client()
    params = {
        "client_id": client_id,
        "redirect_uri": REDIRECT_URI,
        "response_type": "code",
        "scope": " ".join(SCOPES),
        "access_type": "offline",
        "prompt": "consent select_account",
        "state": _make_state(),
    }
    return {"url": f"{AUTH_URL}?{urlencode(params)}"}


@router.get("/auth/google/callback")
async def google_callback(code: str | None = None, state: str | None = None, error: str | None = None):
    if error:
        raise HTTPException(status_code=400, detail=f"Google returned an error: {error}")
    if not code or not state or not _check_state(state):
        raise HTTPException(status_code=400, detail="Google sign-in state was missing, already used, or expired. Return to FlowPilot → Integrations, start Connect Google again, and finish within 30 minutes. Keep the localhost:9000 SSH tunnel open so Google returns to this FlowPilot server.")

    client_id, client_secret = _client()
    async with httpx.AsyncClient(timeout=20) as http:
        r = await http.post(TOKEN_URL, data={
            "code": code,
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": REDIRECT_URI,
            "grant_type": "authorization_code",
        })
    if r.status_code != 200:
        raise HTTPException(status_code=502, detail="Google rejected the login code.")

    data = r.json()
    old = _load_token() or {}
    email = ""
    async with httpx.AsyncClient(timeout=15) as http:
        profile = await http.get("https://www.googleapis.com/oauth2/v2/userinfo",
                                 headers={"Authorization": f"Bearer {data['access_token']}"})
        if profile.status_code == 200:
            email = profile.json().get("email", "")
    _save_token({
        "access_token": data["access_token"],
        "refresh_token": data.get("refresh_token") or old.get("refresh_token"),
        "expires_at": time.time() + data.get("expires_in", 3600) - 60,
        "scope": data.get("scope", ""),
        "email": email or old.get("email", ""),
    })
    return HTMLResponse("<h3>Google connected.</h3><p>You can close this tab and return to FlowPilot.</p>")


@router.post("/auth/google/disconnect")
def google_disconnect():
    if TOKEN_FILE.exists():
        TOKEN_FILE.unlink()
    return {"connected": False}


@router.get("/auth/google/status")
def google_status():
    scope = granted_scopes()
    token = _load_token() or {}
    return {"connected": bool(token), "email": token.get("email", ""), "gmail": "gmail" in scope,
            "calendar": "calendar" in scope, "gmail_send": "gmail.send" in scope,
            "contacts": "contacts.readonly" in scope, "calendar_list": "calendarlist.readonly" in scope}
