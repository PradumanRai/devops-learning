import base64
import html as htmllib
import re
from email.message import EmailMessage
from email.utils import parseaddr

import httpx
from fastapi import HTTPException

from app.google_auth import get_access_token

GMAIL = "https://gmail.googleapis.com/gmail/v1/users/me"
_ID = re.compile(r"^[0-9a-fA-F]{8,32}$")
_ATT = re.compile(r"^[A-Za-z0-9_-]{8,}$")


def check_id(gid: str) -> str:
    if not _ID.match(gid or ""):
        raise HTTPException(status_code=400, detail="Invalid message id.")
    return gid


def b64d(data: str) -> bytes:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


def _strip_html(raw: str) -> str:
    raw = re.sub(r"(?is)<(script|style).*?</\1>", "", raw)
    raw = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</tr>", "\n", raw)
    raw = re.sub(r"<[^>]+>", "", raw)
    raw = htmllib.unescape(raw)
    return re.sub(r"\n\s*\n+", "\n\n", re.sub(r"[ \t]+", " ", raw)).strip()


def _walk(part: dict, plain: list[str], htmls: list[str], atts: list[dict]) -> None:
    body = part.get("body", {}) or {}
    filename = part.get("filename") or ""
    mime = part.get("mimeType", "")
    if filename and body.get("attachmentId"):
        atts.append({"filename": filename, "attachmentId": body["attachmentId"], "size": body.get("size", 0)})
    elif mime == "text/plain" and body.get("data"):
        plain.append(b64d(body["data"]).decode("utf-8", "ignore"))
    elif mime == "text/html" and body.get("data"):
        htmls.append(b64d(body["data"]).decode("utf-8", "ignore"))
    for sub in part.get("parts") or []:
        _walk(sub, plain, htmls, atts)


def headers_of(msg: dict) -> dict:
    return {h["name"].lower(): h["value"] for h in msg.get("payload", {}).get("headers", [])}


def parse_message(msg: dict) -> dict:
    h = headers_of(msg)
    name, address = parseaddr(h.get("from", ""))
    _, reply_to = parseaddr(h.get("reply-to", ""))
    plain: list[str] = []
    htmls: list[str] = []
    atts: list[dict] = []
    _walk(msg.get("payload", {}), plain, htmls, atts)
    body = "\n".join(plain).strip() or _strip_html("\n".join(htmls))
    return {
        "id": msg["id"],
        "thread_id": msg.get("threadId"),
        "sender": name or address,
        "address": address.lower(),
        "reply_to": (reply_to or address).lower(),
        "subject": h.get("subject", "(no subject)"),
        "date": h.get("date", ""),
        "message_id": h.get("message-id", ""),
        "body": body,
        "attachments": atts,
        "snippet": msg.get("snippet", ""),
        "labels": msg.get("labelIds", []),
    }


async def fetch_message(gid: str) -> dict:
    check_id(gid)
    token = await get_access_token()
    async with httpx.AsyncClient(timeout=30) as http:
        r = await http.get(f"{GMAIL}/messages/{gid}", headers={"Authorization": f"Bearer {token}"},
                           params={"format": "full"})
    if r.status_code in (401, 403):
        raise HTTPException(status_code=403, detail="Gmail permission missing. Reconnect Google.")
    if r.status_code != 200:
        raise HTTPException(status_code=502, detail=f"Gmail error {r.status_code}")
    return parse_message(r.json())


async def fetch_attachment(gid: str, att_id: str) -> bytes:
    check_id(gid)
    if not _ATT.match(att_id or ""):
        raise HTTPException(status_code=400, detail="Invalid attachment id.")
    token = await get_access_token()
    async with httpx.AsyncClient(timeout=60) as http:
        r = await http.get(f"{GMAIL}/messages/{gid}/attachments/{att_id}", headers={"Authorization": f"Bearer {token}"})
    if r.status_code != 200:
        raise HTTPException(status_code=502, detail="Could not download the attachment.")
    return b64d(r.json().get("data", ""))


async def send_reply(gid: str, text: str) -> dict:
    """Send a threaded reply to an email. Needs the gmail.send scope."""
    m = await fetch_message(gid)
    token = await get_access_token()
    msg = EmailMessage()
    msg["To"] = m["reply_to"]
    subject = m["subject"]
    msg["Subject"] = subject if subject.lower().startswith("re:") else f"Re: {subject}"
    if m["message_id"]:
        msg["In-Reply-To"] = m["message_id"]
        msg["References"] = m["message_id"]
    msg.set_content(text)
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    body: dict = {"raw": raw}
    if m["thread_id"]:
        body["threadId"] = m["thread_id"]
    async with httpx.AsyncClient(timeout=30) as http:
        r = await http.post(f"{GMAIL}/messages/send", headers={"Authorization": f"Bearer {token}"}, json=body)
    if r.status_code in (401, 403):
        raise HTTPException(status_code=403, detail="Gmail send permission missing. Reconnect Google (Integrations) and allow sending mail.")
    if r.status_code != 200:
        raise HTTPException(status_code=502, detail=f"Gmail send failed ({r.status_code}).")
    return {"to": m["reply_to"], "subject": msg["Subject"]}


async def list_page(limit: int = 50, query: str | None = None, page_token: str | None = None) -> dict:
    """One page of inbox message metadata, with a Gmail cursor for older pages."""
    import asyncio
    token = await get_access_token()
    headers = {"Authorization": f"Bearer {token}"}
    params: dict = {"maxResults": max(1, min(limit, 100)), "labelIds": ["INBOX"]}
    if query:
        params["q"] = query[:200]
    if page_token:
        params["pageToken"] = page_token
    async with httpx.AsyncClient(timeout=30) as http:
        r = await http.get(f"{GMAIL}/messages", headers=headers, params=params)
        if r.status_code in (401, 403):
            raise HTTPException(status_code=403, detail="Gmail permission missing. Reconnect Google.")
        r.raise_for_status()

        async def one(mid: str):
            d = await http.get(f"{GMAIL}/messages/{mid}", headers=headers, params={
                "format": "metadata", "metadataHeaders": ["From", "Subject", "Date"]})
            return d.json() if d.status_code == 200 else None

        msgs = [m for m in await asyncio.gather(*[one(m["id"]) for m in r.json().get("messages", [])]) if m]
    out = []
    for msg in msgs:
        h = headers_of(msg)
        name, address = parseaddr(h.get("from", ""))
        out.append({
            "id": msg["id"], "sender": name or address, "address": address.lower(),
            "subject": h.get("subject", "(no subject)"), "preview": msg.get("snippet", ""),
            "time": h.get("date", ""), "unread": "UNREAD" in msg.get("labelIds", []),
        })
    return {"emails": out, "next_page_token": r.json().get("nextPageToken")}


async def list_recent(limit: int = 10, query: str | None = None) -> list[dict]:
    """Compatibility wrapper for Telegram and other small recent-message views."""
    return (await list_page(limit, query))["emails"]


async def inbox_unread() -> int | None:
    token = await get_access_token()
    async with httpx.AsyncClient(timeout=15) as http:
        r = await http.get(f"{GMAIL}/labels/INBOX", headers={"Authorization": f"Bearer {token}"})
    return r.json().get("messagesUnread") if r.status_code == 200 else None
