import os
import json
import time
from contextlib import asynccontextmanager

import psycopg2
import redis
from psycopg2.extras import RealDictCursor
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

# ---- Configuration (environment variables) ----
# Hostnames "db" and "redis" are the service names from docker-compose.yml.
# Docker's built-in DNS resolves them to the right container: that is service discovery.
DB_CONFIG = {
    "host": os.getenv("POSTGRES_HOST", "db"),
    "port": int(os.getenv("POSTGRES_PORT", "5432")),
    "dbname": os.getenv("POSTGRES_DB", "appdb"),
    "user": os.getenv("POSTGRES_USER", "app_user"),
    "password": os.getenv("POSTGRES_PASSWORD", "change_me"),
}
cache = redis.Redis(
    host=os.getenv("REDIS_HOST", "redis"),
    port=int(os.getenv("REDIS_PORT", "6379")),
    decode_responses=True,
)
CACHE_KEY = "tasks:all"
CACHE_TTL = int(os.getenv("CACHE_TTL", "30"))  # seconds
CORS_ORIGINS = [o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",")]


def get_conn():
    return psycopg2.connect(**DB_CONFIG)


def init_db(retries: int = 15, delay: int = 2):
    for attempt in range(1, retries + 1):
        try:
            with get_conn() as conn, conn.cursor() as cur:
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS tasks (
                        id SERIAL PRIMARY KEY,
                        title TEXT NOT NULL,
                        done BOOLEAN NOT NULL DEFAULT FALSE,
                        created_at TIMESTAMP NOT NULL DEFAULT NOW()
                    )
                    """
                )
            print("Database ready", flush=True)
            return
        except psycopg2.OperationalError as exc:
            print(f"Waiting for database ({attempt}/{retries}): {exc}", flush=True)
            time.sleep(delay)
    raise RuntimeError("Database not reachable")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title="Multi-container Tasks API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)


class TaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)


@app.get("/health")
def health():
    status = {"api": "ok"}
    try:
        with get_conn() as conn, conn.cursor() as cur:
            cur.execute("SELECT 1")
        status["postgres"] = "ok"
    except Exception as exc:
        status["postgres"] = f"error: {exc}"
    try:
        cache.ping()
        status["redis"] = "ok"
    except Exception as exc:
        status["redis"] = f"error: {exc}"
    if any(v != "ok" for v in status.values()):
        raise HTTPException(status_code=503, detail=status)
    return status


@app.get("/api/tasks")
def list_tasks():
    """Cache-aside pattern: try Redis first, fall back to PostgreSQL."""
    cached = cache.get(CACHE_KEY)
    if cached:
        return {"source": "cache", "tasks": json.loads(cached)}

    with get_conn() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            "SELECT id, title, done, created_at::text AS created_at FROM tasks ORDER BY id DESC"
        )
        tasks = cur.fetchall()
    cache.set(CACHE_KEY, json.dumps(tasks), ex=CACHE_TTL)
    return {"source": "database", "tasks": tasks}


@app.post("/api/tasks", status_code=201)
def create_task(task: TaskIn):
    with get_conn() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            "INSERT INTO tasks (title) VALUES (%s) "
            "RETURNING id, title, done, created_at::text AS created_at",
            (task.title.strip(),),
        )
        row = cur.fetchone()
    cache.delete(CACHE_KEY)  # invalidate the cache after a write
    return row


@app.patch("/api/tasks/{task_id}/toggle")
def toggle_task(task_id: int):
    with get_conn() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            "UPDATE tasks SET done = NOT done WHERE id = %s "
            "RETURNING id, title, done, created_at::text AS created_at",
            (task_id,),
        )
        row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Task not found")
    cache.delete(CACHE_KEY)
    return row


@app.delete("/api/tasks/{task_id}")
def delete_task(task_id: int):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM tasks WHERE id = %s", (task_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Task not found")
    cache.delete(CACHE_KEY)
    return {"deleted": task_id}


@app.get("/api/stats")
def stats():
    """Page-visit counter stored in Redis (persisted with appendonly + a volume)."""
    visits = cache.incr("visits")
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM tasks")
        total = cur.fetchone()[0]
    return {"visits": visits, "total_tasks": total}
