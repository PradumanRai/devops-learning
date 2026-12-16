from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def now() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(100))
    role: Mapped[str] = mapped_column(String(20), default="developer")  # admin | developer | viewer
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Template(Base):
    __tablename__ = "templates"
    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(Text, default="")
    category: Mapped[str] = mapped_column(String(30), default="web")
    image: Mapped[str] = mapped_column(String(200))
    container_port: Mapped[int | None] = mapped_column(Integer, nullable=True)
    env: Mapped[dict] = mapped_column(JSON, default=dict)
    memory_mb: Mapped[int] = mapped_column(Integer, default=256)
    cpus: Mapped[float] = mapped_column(Float, default=0.5)


class Deployment(Base):
    __tablename__ = "deployments"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    owner: Mapped[User] = relationship(lazy="joined")
    template_slug: Mapped[str | None] = mapped_column(String(50), nullable=True)
    image: Mapped[str] = mapped_column(String(200))
    container_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="deploying")  # deploying|running|stopped|failed
    host_port: Mapped[int | None] = mapped_column(Integer, nullable=True)
    container_port: Mapped[int | None] = mapped_column(Integer, nullable=True)
    env: Mapped[dict] = mapped_column(JSON, default=dict)
    memory_mb: Mapped[int] = mapped_column(Integer, default=256)
    cpus: Mapped[float] = mapped_column(Float, default=0.5)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class DeploymentEvent(Base):
    __tablename__ = "deployment_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    deployment_id: Mapped[int | None] = mapped_column(ForeignKey("deployments.id", ondelete="SET NULL"), nullable=True, index=True)
    deployment_name: Mapped[str] = mapped_column(String(50))
    owner_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    username: Mapped[str] = mapped_column(String(50))
    action: Mapped[str] = mapped_column(String(20))  # deploy|start|stop|restart|delete
    status: Mapped[str] = mapped_column(String(20))  # success|failed
    message: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)
