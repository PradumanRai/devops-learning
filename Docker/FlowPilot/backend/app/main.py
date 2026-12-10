import asyncio
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import tg
from app.contacts_api import router as contacts_router
from app.core_api import router as core_router
from app.gmail_sync import router as gmail_router, sync_loop
from app.google_auth import router as google_router
from app.google_data import router as google_data_router
from app.meetings_api import router as meetings_router
from app.proposals import router as proposals_router
from app.scheduler import scheduler_loop
from app.security import api_key_middleware, auth_enabled
from app.telegram_bot import bot_loop


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not auth_enabled():
        print("[security] FLOWPILOT_API_KEY is not set — the API is open to your network", flush=True)
    tasks = [asyncio.create_task(f()) for f in (sync_loop, bot_loop, scheduler_loop)]
    yield
    for t in tasks:
        t.cancel()


app = FastAPI(title="FlowPilot API", version="2.0", lifespan=lifespan)

# Order matters: CORS is added last so it is the outermost layer and also decorates 401 responses.
app.middleware("http")(api_key_middleware)
extra = [o.strip() for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=extra,
    allow_origin_regex=r"http://(localhost|127\.0\.0\.1|192\.168\.\d{1,3}\.\d{1,3}|10\.\d{1,3}\.\d{1,3}\.\d{1,3}):\d{4,5}",
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
def root():
    return {"app": "FlowPilot", "version": "2.0", "status": "running"}


for r in (core_router, google_router, google_data_router, tg.router, contacts_router, meetings_router, proposals_router, gmail_router):
    app.include_router(r)
