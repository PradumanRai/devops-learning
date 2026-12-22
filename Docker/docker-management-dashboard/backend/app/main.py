
import logging
import os
import secrets
from datetime import datetime, timezone
from typing import Optional

import docker
from docker.errors import APIError, DockerException, NotFound
from fastapi import FastAPI, Header, HTTPException, Query


# --------------------------------------------------
# Docker Configuration
# --------------------------------------------------

KEY = os.environ.get("DASHBOARD_API_KEY", "")
logger = logging.getLogger("docker_dashboard")

if len(KEY) < 24:
    raise RuntimeError(
        "Set DASHBOARD_API_KEY to a secret of at least 24 characters"
    )

# Supplying an API version prevents docker-py from probing the daemon while
# importing the app. Actual connectivity is checked by /api/ready and requests.
d = docker.from_env(version=os.environ.get("DOCKER_API_VERSION", "1.41"))


app = FastAPI(
    title="Docker Management Dashboard API",
    version="1.0.0"
)


# --------------------------------------------------
# Docker error and audit helpers
# --------------------------------------------------

def docker_error(operation, error, conflict=False):
    """Log Docker diagnostics on the server and return a safe API error."""
    logger.error(
        "Docker operation failed: %s: %s",
        operation,
        error,
        exc_info=(type(error), error, error.__traceback__)
    )
    if isinstance(error, NotFound):
        return HTTPException(status_code=404, detail="Docker resource not found")
    if isinstance(error, APIError):
        status_code = 409 if conflict else 502
        return HTTPException(status_code=status_code, detail="Docker operation failed")
    return HTTPException(status_code=502, detail="Docker Engine is unavailable")


def audit(operation, outcome, resource_id=None):
    logger.info(
        "audit timestamp=%s operation=%s outcome=%s resource_id=%s",
        datetime.now(timezone.utc).isoformat(), operation, outcome, resource_id or "unknown"
    )


# --------------------------------------------------
# Authentication
# --------------------------------------------------

def auth(authorization: Optional[str]):
    expected = f"Bearer {KEY}".encode("utf-8")
    supplied = authorization.encode("utf-8") if authorization is not None else b""
    if not secrets.compare_digest(supplied, expected):
        raise HTTPException(
            status_code=401,
            detail="Invalid or missing dashboard API key"
        )


# --------------------------------------------------
# Container Helper
# --------------------------------------------------

def get_container(cid):
    try:
        return d.containers.get(cid)

    except DockerException as e:
        raise docker_error("get_container", e)


# --------------------------------------------------
# Health Check
# --------------------------------------------------

@app.get("/api/health")
def health():
    return {
        "status": "ok"
    }


@app.get("/api/ready")
def readiness():
    try:
        connected = bool(d.ping())
    except DockerException as e:
        logger.warning("Docker readiness check failed: %s", type(e).__name__)
        raise HTTPException(status_code=503, detail="Docker Engine is unavailable")
    if not connected:
        raise HTTPException(status_code=503, detail="Docker Engine is unavailable")
    return {"status": "ready", "docker": "connected"}


# --------------------------------------------------
# List Containers
# --------------------------------------------------

@app.get("/api/containers")
def containers(
    all: bool = Query(True),
    authorization: Optional[str] = Header(None)
):
    auth(authorization)

    try:
        out = []

        for c in d.containers.list(all=all):
            c.reload()

            # Read image name from container metadata.
            # This avoids inspecting a missing Docker image.
            image_name = (
                c.attrs.get("Config", {}).get("Image")
                or "unknown"
            )

            out.append({
                "id": c.short_id,
                "name": c.name,
                "image": image_name,
                "status": c.status,
                "created": c.attrs.get("Created")
            })

        return out

    except DockerException as e:
        raise docker_error("list_containers", e)


# --------------------------------------------------
# Start / Stop / Restart Containers
# --------------------------------------------------

@app.post("/api/containers/{cid}/{action}")
def container_action(
    cid: str,
    action: str,
    authorization: Optional[str] = Header(None)
):
    auth(authorization)

    if action not in ("start", "stop", "restart"):
        raise HTTPException(
            status_code=400,
            detail="Unsupported action"
        )

    try:
        c = d.containers.get(cid)

        if action == "start":
            c.start()

        elif action == "stop":
            c.stop(timeout=10)

        elif action == "restart":
            c.restart(timeout=10)

        c.reload()

        result = {
            "id": c.short_id,
            "name": c.name,
            "status": c.status,
            "action": action
        }

    except DockerException as e:
        audit(action, "failure", cid)
        raise docker_error("container_" + action, e, conflict=True)

    audit(action, "success", cid)
    return result


# --------------------------------------------------
# Container Logs
# --------------------------------------------------

@app.get("/api/containers/{cid}/logs")
def container_logs(
    cid: str,
    tail: int = Query(200, ge=1, le=2000),
    authorization: Optional[str] = Header(None)
):
    auth(authorization)

    c = get_container(cid)

    try:
        log_data = c.logs(
            tail=tail,
            timestamps=True,
            stdout=True,
            stderr=True
        )

        return {
            "id": c.short_id,
            "name": c.name,
            "logs": log_data.decode(
                "utf-8",
                errors="replace"
            )
        }

    except DockerException as e:
        raise docker_error("container_logs", e, conflict=True)


# --------------------------------------------------
# CPU and Memory Statistics
# --------------------------------------------------

def calculate_cpu(stats):
    cpu = stats.get("cpu_stats", {})
    previous = stats.get("precpu_stats", {})

    cpu_delta = (
        cpu.get("cpu_usage", {}).get("total_usage", 0)
        - previous.get("cpu_usage", {}).get("total_usage", 0)
    )

    system_delta = (
        cpu.get("system_cpu_usage", 0)
        - previous.get("system_cpu_usage", 0)
    )

    online_cpus = (
        cpu.get("online_cpus")
        or len(cpu.get("cpu_usage", {}).get("percpu_usage") or [])
        or 1
    )

    if cpu_delta > 0 and system_delta > 0:
        return round(
            (cpu_delta / system_delta) * online_cpus * 100,
            2
        )

    return 0.0


@app.get("/api/containers/{cid}/stats")
def container_stats(
    cid: str,
    authorization: Optional[str] = Header(None)
):
    auth(authorization)

    c = get_container(cid)

    if c.status != "running":
        raise HTTPException(
            status_code=409,
            detail="Container is not running"
        )

    try:
        stats = c.stats(stream=False)

        memory = stats.get("memory_stats", {})

        usage = memory.get("usage", 0)
        limit = memory.get("limit", 0)

        memory_stats = memory.get("stats", {})

        cache = memory_stats.get(
            "inactive_file",
            memory_stats.get("cache", 0)
        )

        used_memory = max(usage - cache, 0)

        memory_percent = (
            round((used_memory / limit) * 100, 2)
            if limit else 0
        )

        return {
            "cpu_percent": calculate_cpu(stats),
            "memory_usage": used_memory,
            "memory_limit": limit,
            "memory_percent": memory_percent
        }

    except DockerException as e:
        raise docker_error("container_stats", e)


# --------------------------------------------------
# List Docker Images
# --------------------------------------------------

@app.get("/api/images")
def list_images(
    authorization: Optional[str] = Header(None)
):
    auth(authorization)

    try:
        images = []

        for image in d.images.list():

            images.append({
                "id": image.short_id.replace("sha256:", ""),
                "full_id": image.id,
                "tags": image.tags or ["<none>:<none>"],
                "size": image.attrs.get("Size", 0),
                "created": image.attrs.get("Created")
            })

        return images

    except DockerException as e:
        raise docker_error("list_images", e)


# --------------------------------------------------
# Delete Docker Image
# --------------------------------------------------

@app.delete("/api/images/{image_id}")
def delete_image(
    image_id: str,
    authorization: Optional[str] = Header(None)
):
    auth(authorization)

    try:
        d.images.remove(
            image_id,
            force=False,
            noprune=False
        )

        result = {
            "deleted": image_id,
            "status": "success"
        }

    except DockerException as e:
        audit("image_delete", "failure", image_id)
        raise docker_error("image_delete", e, conflict=True)

    audit("image_delete", "success", image_id)
    return result
