from sqlalchemy.orm import Session

from .config import get_settings
from .models import Template, User
from .security import hash_password

TEMPLATES = [
    dict(slug="nginx", name="Nginx Web Server", category="web", image="nginx:1.27-alpine", container_port=80,
         description="Lightweight static web server and reverse proxy.", memory_mb=128, cpus=0.25),
    dict(slug="whoami", name="Whoami", category="web", image="traefik/whoami:v1.10", container_port=80,
         description="Tiny HTTP service that prints request info - perfect for smoke tests.", memory_mb=64, cpus=0.1),
    dict(slug="uptime-kuma", name="Uptime Kuma", category="monitoring", image="louislam/uptime-kuma:1", container_port=3001,
         description="Self-hosted uptime monitor with a beautiful status UI.", memory_mb=512, cpus=0.5),
    dict(slug="adminer", name="Adminer", category="tools", image="adminer:4", container_port=8080,
         description="Single-file database management UI for Postgres, MySQL and more.", memory_mb=128, cpus=0.25),
    dict(slug="redis", name="Redis", category="database", image="redis:7-alpine", container_port=6379,
         description="In-memory data store for caching and queues.", memory_mb=256, cpus=0.5),
    dict(slug="postgres", name="PostgreSQL 16", category="database", image="postgres:16-alpine", container_port=5432,
         env={"POSTGRES_PASSWORD": "change-me", "POSTGRES_DB": "app"},
         description="Relational database. Set POSTGRES_PASSWORD before deploying.", memory_mb=512, cpus=1.0),
    dict(slug="httpd", name="Apache HTTPD", category="web", image="httpd:2.4-alpine", container_port=80,
         description="The classic Apache web server.", memory_mb=128, cpus=0.25),
    dict(slug="node-red", name="Node-RED", category="automation", image="nodered/node-red:latest", container_port=1880,
         description="Low-code flow editor for wiring APIs, devices and services.", memory_mb=512, cpus=0.5),
]


def seed(db: Session) -> None:
    s = get_settings()
    if not db.query(User).filter_by(username=s.admin_username).first():
        db.add(User(username=s.admin_username, password_hash=hash_password(s.admin_password), role="admin"))
    existing = {t.slug for t in db.query(Template).all()}
    for t in TEMPLATES:
        if t["slug"] not in existing:
            db.add(Template(**{"env": {}, **t}))
    db.commit()
