import os
import httpx


def get_telegram_config():
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    enabled = os.getenv("TELEGRAM_ENABLED", "false").lower() == "true"

    if not enabled:
        raise RuntimeError("Telegram notifications are disabled.")

    if not token:
        raise RuntimeError("Telegram bot token is missing.")

    if not chat_id:
        raise RuntimeError("Telegram chat ID is missing.")

    return token, chat_id


async def send_telegram_message(message: str):
    token, chat_id = get_telegram_config()

    url = f"https://api.telegram.org/bot{token}/sendMessage"

    payload = {
        "chat_id": chat_id,
        "text": message
    }

    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.post(url, json=payload)

    try:
        result = response.json()
    except ValueError:
        raise RuntimeError("Telegram returned an invalid response.")

    if response.status_code != 200 or not result.get("ok"):
        description = result.get("description", "Unknown Telegram API error")
        raise RuntimeError(f"Telegram API error: {description}")

    return result


async def get_telegram_updates():
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()

    if not token:
        raise RuntimeError("Telegram bot token is missing.")

    url = f"https://api.telegram.org/bot{token}/getUpdates"

    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.get(url)

    try:
        result = response.json()
    except ValueError:
        raise RuntimeError("Telegram returned an invalid response.")

    if response.status_code != 200 or not result.get("ok"):
        description = result.get("description", "Unknown Telegram API error")
        raise RuntimeError(f"Telegram API error: {description}")

    return result.get("result", [])
