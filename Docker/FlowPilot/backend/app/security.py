import hmac
import os

from fastapi import Request
from fastapi.responses import JSONResponse

# Public paths: health check, Google's redirect back (it cannot send a header),
# root, login-key discovery, and Pub/Sub (which validates its own URL secret).
EXEMPT = {"/", "/health/live", "/auth/google/callback", "/auth/required", "/gmail/push"}


def auth_enabled() -> bool:
    return bool(os.getenv("FLOWPILOT_API_KEY", "").strip())


async def api_key_middleware(request: Request, call_next):
    key = os.getenv("FLOWPILOT_API_KEY", "").strip()
    if not key or request.method == "OPTIONS" or request.url.path in EXEMPT:
        return await call_next(request)
    supplied = request.headers.get("x-api-key", "")
    if hmac.compare_digest(supplied.encode(), key.encode()):
        return await call_next(request)
    return JSONResponse({"detail": "Unauthorized"}, status_code=401)
