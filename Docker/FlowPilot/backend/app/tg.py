import asyncio
import json
import os
import tempfile
from pathlib import Path

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

router = APIRouter()


def _config_path() -> Path:
    return Path(os.getenv("TELEGRAM_CONFIG_FILE", str(Path(os.getenv("GOOGLE_SECRETS_DIR", "/secrets")) / "telegram.json")))


def _config() -> tuple[str, str] | None:
    if os.getenv("TELEGRAM_ENABLED", "true").strip().lower() in ("0", "false", "no", "off"):
        return None
    path = _config_path()
    if path.exists():
        try:
            saved = json.loads(path.read_text())
            if saved.get("disabled"):
                return None
            token, chat_id = str(saved.get("bot_token", "")).strip(), str(saved.get("chat_id", "")).strip()
            return (token, chat_id) if token and chat_id else None
        except Exception:
            return None
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        return None
    return token, chat_id


def is_configured() -> bool:
    return _config() is not None


def owner_chat() -> str:
    cfg = _config()
    return cfg[1] if cfg else ""


def _markup(buttons: list[list[tuple[str, str]]] | None) -> dict | None:
    if not buttons:
        return None
    return {"inline_keyboard": [[{"text": label[:60], "callback_data": data[:64]} for label, data in row] for row in buttons]}


async def call(method: str, payload: dict | None = None, timeout: int = 15) -> dict | None:
    cfg = _config()
    if not cfg:
        return None
    try:
        async with httpx.AsyncClient(timeout=timeout) as http:
            r = await http.post(f"https://api.telegram.org/bot{cfg[0]}/{method}", json=payload or {})
        if r.status_code != 200:
            print(f"[telegram] {method} -> HTTP {r.status_code}", flush=True)
            return None
        return r.json()
    except Exception as exc:
        print(f"[telegram] {method} failed: {type(exc).__name__}", flush=True)
        return None


async def send(text: str, buttons: list[list[tuple[str, str]]] | None = None) -> bool:
    cfg = _config()
    if not cfg:
        return False
    payload: dict = {"chat_id": cfg[1], "text": text[:4000], "disable_web_page_preview": True}
    mk = _markup(buttons)
    if mk:
        payload["reply_markup"] = mk
    res = await call("sendMessage", payload)
    return bool(res and res.get("ok"))


def _chunks(text: str, size: int = 3800) -> list[str]:
    out: list[str] = []
    while len(text) > size:
        cut = text.rfind("\n", 0, size)
        cut = cut if cut > size // 2 else size
        out.append(text[:cut])
        text = text[cut:].lstrip("\n")
    out.append(text)
    return out


async def send_chunks(text: str, max_parts: int = 8) -> None:
    parts = _chunks(text)
    for i, part in enumerate(parts[:max_parts]):
        await send(part)
        await asyncio.sleep(0.3)
    if len(parts) > max_parts:
        await send("… (email truncated — open it in Gmail for the rest)")


async def edit(message_id: int, text: str, buttons: list[list[tuple[str, str]]] | None = None) -> None:
    cfg = _config()
    if not cfg:
        return
    payload: dict = {"chat_id": cfg[1], "message_id": message_id, "text": text[:4000], "disable_web_page_preview": True}
    mk = _markup(buttons)
    payload["reply_markup"] = mk if mk else {"inline_keyboard": []}
    await call("editMessageText", payload)


async def answer_cb(callback_id: str, text: str = "") -> None:
    await call("answerCallbackQuery", {"callback_query_id": callback_id, "text": text[:180]})


async def send_document(filename: str, data: bytes, caption: str = "") -> bool:
    cfg = _config()
    if not cfg:
        return False
    try:
        async with httpx.AsyncClient(timeout=120) as http:
            r = await http.post(
                f"https://api.telegram.org/bot{cfg[0]}/sendDocument",
                data={"chat_id": cfg[1], "caption": caption[:900]},
                files={"document": (filename, data)},
            )
        return r.status_code == 200
    except Exception:
        return False


def email_buttons(gid: str, n_files: int = 0, extra_rows: list[list[tuple[str, str]]] | None = None):
    row1 = [("📖 Full email", f"full:{gid}")]
    if n_files:
        row1.append((f"📎 Files ({n_files})", f"files:{gid}"))
    return (extra_rows or []) + [row1, [("✉️ Reply", f"reply:{gid}"), ("📅 Schedule", f"sched:{gid}")]]


class TelegramConnectIn(BaseModel):
    bot_token: str = ""
    chat_id: str = ""


def _save_credentials(token: str, chat_id: str, disabled: bool = False) -> None:
    path = _config_path()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(path.parent, 0o700)
    fd, tmp = tempfile.mkstemp(prefix=".telegram-", dir=str(path.parent))
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump({"bot_token": token, "chat_id": chat_id, "disabled": disabled}, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
        os.chmod(path, 0o600)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


async def _verify(token: str, chat_id: str) -> tuple[str, str]:
    if not token or len(token) > 200 or not chat_id or len(chat_id) > 100:
        raise HTTPException(status_code=400, detail="Enter both the Telegram bot token and your chat ID.")
    async with httpx.AsyncClient(timeout=15) as http:
        me = await http.get(f"https://api.telegram.org/bot{token}/getMe")
        if me.status_code != 200 or not me.json().get("ok"):
            raise HTTPException(status_code=400, detail="Telegram rejected this bot token. Check it with @BotFather.")
        bot = me.json().get("result", {}).get("username", "")
        sent = await http.post(f"https://api.telegram.org/bot{token}/sendMessage",
                               json={"chat_id": chat_id, "text": "✅ FlowPilot Telegram connection verified."})
        if sent.status_code != 200 or not sent.json().get("ok"):
            description = sent.json().get("description", "")[:180] if sent.headers.get("content-type", "").startswith("application/json") else ""
            raise HTTPException(status_code=400, detail=f"Bot token is valid, but Telegram could not message this chat. Open the bot and send /start, then check the chat ID. {description}".strip())
    return bot, chat_id


@router.get("/telegram/connection")
async def telegram_connection():
    cfg = _config()
    if not cfg:
        return {"configured": False, "reachable": False, "bot": None, "chat_hint": None, "source": None}
    me = await call("getMe")
    result = (me or {}).get("result", {})
    return {"configured": True, "reachable": bool(me and me.get("ok")),
            "bot": result.get("username"), "chat_hint": f"…{cfg[1][-4:]}" if len(cfg[1]) > 4 else "••••",
            "source": "file" if _config_path().exists() else "environment"}


@router.post("/telegram/connect")
async def telegram_connect(data: TelegramConnectIn):
    old = _config()
    token = data.bot_token.strip() or (old[0] if old else "")
    chat_id = data.chat_id.strip() or (old[1] if old else "")
    bot, _ = await _verify(token, chat_id)
    _save_credentials(token, chat_id)
    return {"connected": True, "bot": bot, "chat_hint": f"…{chat_id[-4:]}" if len(chat_id) > 4 else "••••"}


@router.delete("/telegram/connection")
async def telegram_disconnect():
    _save_credentials("", "", disabled=True)
    return {"connected": False}


@router.post("/telegram/test")
async def telegram_test():
    if not is_configured():
        raise HTTPException(status_code=400, detail="Telegram is not configured (bot token / chat id missing).")
    ok = await send("✅ FlowPilot: Telegram connection works. Send /help to see what I can do.")
    if not ok:
        raise HTTPException(status_code=502, detail="Telegram rejected the message. Check the bot token and chat id.")
    return {"sent": True}


@router.get("/telegram/status")
async def telegram_status():
    if not is_configured():
        return {"configured": False}
    me = await call("getMe")
    user = (me or {}).get("result", {})
    return {"configured": True, "bot": user.get("username"), "reachable": bool(me and me.get("ok"))}
