import os
import time

import psycopg2
from psycopg2.extras import RealDictCursor
from flask import Flask, jsonify, request

app = Flask(__name__)

# All configuration comes from environment variables (see .env)
DB_CONFIG = {
    "host": os.getenv("POSTGRES_HOST", "db"),  # "db" = service name in docker-compose
    "port": int(os.getenv("POSTGRES_PORT", "5432")),
    "dbname": os.getenv("POSTGRES_DB", "notesdb"),
    "user": os.getenv("POSTGRES_USER", "notes_user"),
    "password": os.getenv("POSTGRES_PASSWORD", "change_me"),
}
APP_NAME = os.getenv("APP_NAME", "Dockerized Flask App")


def get_conn():
    return psycopg2.connect(**DB_CONFIG)


def init_db(retries=10, delay=2):
    """Create the table, retrying while Postgres is starting up."""
    for attempt in range(1, retries + 1):
        try:
            with get_conn() as conn, conn.cursor() as cur:
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS notes (
                        id SERIAL PRIMARY KEY,
                        content TEXT NOT NULL,
                        created_at TIMESTAMP DEFAULT NOW()
                    )
                    """
                )
            print("Database ready.", flush=True)
            return
        except psycopg2.OperationalError as exc:
            print(f"DB not ready (attempt {attempt}/{retries}): {exc}", flush=True)
            time.sleep(delay)
    raise RuntimeError("Could not connect to the database")


@app.route("/")
def index():
    return jsonify(
        app=APP_NAME,
        endpoints=["/health", "GET /notes", "POST /notes", "DELETE /notes/<id>"],
    )


@app.route("/health")
def health():
    try:
        with get_conn() as conn, conn.cursor() as cur:
            cur.execute("SELECT 1")
        return jsonify(status="ok", database="connected")
    except Exception as exc:
        return jsonify(status="error", detail=str(exc)), 503


@app.route("/notes", methods=["GET"])
def list_notes():
    with get_conn() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("SELECT id, content, created_at FROM notes ORDER BY id")
        return jsonify(cur.fetchall())


@app.route("/notes", methods=["POST"])
def add_note():
    data = request.get_json(silent=True) or {}
    content = (data.get("content") or "").strip()
    if not content:
        return jsonify(error="'content' is required"), 400
    with get_conn() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            "INSERT INTO notes (content) VALUES (%s) RETURNING id, content, created_at",
            (content,),
        )
        return jsonify(cur.fetchone()), 201


@app.route("/notes/<int:note_id>", methods=["DELETE"])
def delete_note(note_id):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM notes WHERE id = %s", (note_id,))
        if cur.rowcount == 0:
            return jsonify(error="not found"), 404
    return jsonify(deleted=note_id)


init_db()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
