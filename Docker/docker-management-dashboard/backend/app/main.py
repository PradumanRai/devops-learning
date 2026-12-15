
import os
import docker

from typing import Optional
from docker.errors import DockerException, NotFound, APIError
from fastapi import FastAPI, Header, HTTPException, Query


# --------------------------------------------------
# Docker Configuration
# --------------------------------------------------

KEY = os.environ.get("DASHBOARD_API_KEY", "")

if len(KEY) < 24:
    raise RuntimeError(
        "Set DASHBOARD_API_KEY to a secret of at least 24 characters"
    )

try:
    d = docker.from_env()
    d.ping()
except DockerException as e:
    raise RuntimeError(f"Docker Engine connection failed: {e}")


app = FastAPI(
    title="Docker Management Dashboard API",
    version="1.0.0"
)


# --------------------------------------------------
# Authentication
# --------------------------------------------------

def auth(authorization: Optional[str]):
    if authorization != f"Bearer {KEY}":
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

    except NotFound:
        raise HTTPException(
            status_code=404,
            detail="Container not found"
        )

    except DockerException as e:
        raise HTTPException(
            status_code=502,
            detail=str(e)
        )


# --------------------------------------------------
# Health Check
# --------------------------------------------------

@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "docker": "connected"
    }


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
        raise HTTPException(
            status_code=502,
            detail=str(e)
        )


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

    c = get_container(cid)

    try:
        if action == "start":
            c.start()

        elif action == "stop":
            c.stop(timeout=10)

        elif action == "restart":
            c.restart(timeout=10)

        c.reload()

        return {
            "id": c.short_id,
            "name": c.name,
            "status": c.status,
            "action": action
        }

    except APIError as e:
        raise HTTPException(
            status_code=409,
            detail=str(e)
        )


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

    except APIError as e:
        raise HTTPException(
            status_code=409,
            detail=str(e)
        )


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

    except APIError as e:
        raise HTTPException(
            status_code=502,
            detail=str(e)
        )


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
        raise HTTPException(
            status_code=502,
            detail=str(e)
        )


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

        return {
            "deleted": image_id,
            "status": "success"
        }

    except NotFound:
        raise HTTPException(
            status_code=404,
            detail="Image not found"
        )

    except APIError as e:
        raise HTTPException(
            status_code=409,
            detail=str(e)
        )
