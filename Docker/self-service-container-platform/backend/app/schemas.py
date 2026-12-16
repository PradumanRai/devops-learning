import re
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,38}[a-z0-9]$")
ROLES = ("admin", "developer", "viewer")


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Credentials(BaseModel):
    username: str = Field(min_length=3, max_length=50, pattern=r"^[A-Za-z0-9_.-]+$")
    password: str = Field(min_length=8, max_length=128)


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserOut(ORM):
    id: int
    username: str
    role: str
    is_active: bool
    created_at: datetime


class UserUpdate(BaseModel):
    role: str | None = None
    is_active: bool | None = None

    @field_validator("role")
    @classmethod
    def valid_role(cls, v):
        if v is not None and v not in ROLES:
            raise ValueError(f"role must be one of {ROLES}")
        return v


class TemplateIn(BaseModel):
    slug: str = Field(pattern=r"^[a-z0-9-]{2,50}$")
    name: str
    description: str = ""
    category: str = "web"
    image: str
    container_port: int | None = None
    env: dict[str, str] = {}
    memory_mb: int = 256
    cpus: float = 0.5


class TemplateOut(ORM, TemplateIn):
    id: int


class DeploymentCreate(BaseModel):
    name: str
    template_slug: str | None = None
    image: str | None = None
    container_port: int | None = Field(default=None, ge=1, le=65535)
    env: dict[str, str] = {}
    memory_mb: int | None = Field(default=None, ge=64)
    cpus: float | None = Field(default=None, gt=0)

    @field_validator("name")
    @classmethod
    def valid_name(cls, v):
        v = v.strip().lower()
        if not NAME_RE.match(v):
            raise ValueError("name must be 3-40 chars: lowercase letters, digits, hyphens")
        return v

    @field_validator("env")
    @classmethod
    def valid_env(cls, v):
        for k in v:
            if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", k):
                raise ValueError(f"invalid env var name: {k}")
        return v


class DeploymentOut(ORM):
    id: int
    name: str
    owner_id: int
    owner_name: str = ""
    template_slug: str | None
    image: str
    status: str
    host_port: int | None
    container_port: int | None
    url: str | None = None
    env: dict
    memory_mb: int
    cpus: float
    error: str | None
    created_at: datetime
    updated_at: datetime
    can_manage: bool = False


class EventOut(ORM):
    id: int
    deployment_id: int | None
    deployment_name: str
    username: str
    action: str
    status: str
    message: str
    created_at: datetime
