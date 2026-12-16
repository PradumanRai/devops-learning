"""Background task: samples container stats, stores history in Redis and feeds Prometheus."""
import asyncio
import logging
import time

from . import metrics
from .config import get_settings
from .db import SessionLocal
from .docker_service import get_docker
from .models import Deployment
from .store import get_store

log = logging.getLogger("scp.sampler")


def sample_once() -> None:
    docker_svc, store = get_docker(), get_store()
    with SessionLocal() as db:
        deployments = db.query(Deployment).filter(Deployment.container_id.isnot(None)).all()
        counts = {"deploying": 0, "running": 0, "stopped": 0, "failed": 0}
        for d in deployments:
            live = docker_svc.status(d.container_id)
            if live == "missing" and d.status != "failed":
                d.status, d.error = "failed", "Container disappeared from the Docker host"
            elif live in ("running", "stopped") and d.status in ("running", "stopped"):
                d.status = live
            counts[d.status] = counts.get(d.status, 0) + 1
            if d.status != "running":
                metrics.forget(d.name, d.owner.username)
                continue
            st = docker_svc.stats(d.container_id)
            if not st:
                continue
            store.push_sample(d.id, {"t": int(time.time()), **st})
            lbl = (d.name, d.owner.username)
            metrics.CPU.labels(*lbl).set(st["cpu_percent"])
            metrics.MEM.labels(*lbl).set(st["memory_bytes"])
            metrics.MEM_LIMIT.labels(*lbl).set(st["memory_limit"])
            metrics.NET_RX.labels(*lbl).set(st["net_rx"])
            metrics.NET_TX.labels(*lbl).set(st["net_tx"])
        db.commit()
        for status, n in counts.items():
            metrics.BY_STATUS.labels(status).set(n)


async def sampler_loop() -> None:
    interval = get_settings().stats_interval_seconds
    loop = asyncio.get_running_loop()
    while True:
        try:
            await loop.run_in_executor(None, sample_once)
        except Exception:  # noqa: BLE001
            log.exception("sampler iteration failed")
        await asyncio.sleep(interval)
