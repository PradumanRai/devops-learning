import asyncio
import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.exc import OperationalError

from . import metrics, models  # noqa: F401  (models import registers tables)
from .config import get_settings
from .db import Base, SessionLocal, engine
from .routers import auth, deployments, templates, users
from .sampler import sampler_loop
from .seed import seed
from .store import get_store

log = logging.getLogger("scp")
logging.basicConfig(level=logging.INFO)


def init_db(retries: int = 30) -> None:
    for attempt in range(retries):
        try:
            Base.metadata.create_all(engine)
            with SessionLocal() as db:
                seed(db)
            return
        except OperationalError as exc:
            log.warning("database not ready (%s/%s): %s", attempt + 1, retries, str(exc).splitlines()[0])
            time.sleep(2)
    raise RuntimeError("database never became available")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    task = asyncio.create_task(sampler_loop()) if get_settings().stats_interval_seconds > 0 else None
    yield
    if task:
        task.cancel()


app = FastAPI(title="Self-Service Container Platform", version="1.0.0", lifespan=lifespan)
origins = [o.strip() for o in get_settings().cors_origins.split(",")]
app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["*"], allow_headers=["*"],
                   allow_credentials=origins != ["*"])
app.middleware("http")(metrics.http_metrics)

for r in (auth.router, users.router, templates.router, deployments.router):
    app.include_router(r)


@app.get("/health", tags=["system"])
def health():
    from .docker_service import get_docker
    return {"status": "ok", "redis": get_store().backend, "docker": get_docker().ping()}


@app.get("/metrics", include_in_schema=False)
def prometheus_metrics():
    return metrics.metrics_response()
