from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg2://scp:scp@postgres:5432/scp"
    redis_url: str = "redis://redis:6379/0"

    jwt_secret: str = "change-me-in-production"
    jwt_expire_minutes: int = 480

    admin_username: str = "admin"
    admin_password: str = "admin12345"
    allow_registration: bool = True
    default_role: str = "developer"  # role given to self-registered users

    # Host ports handed out to deployed apps (kept away from common ports)
    app_port_start: int = 20000
    app_port_end: int = 20100
    public_host: str = "localhost"  # hostname shown in app URLs

    docker_network: str = "scp-apps"
    default_memory_mb: int = 256
    default_cpus: float = 0.5
    max_memory_mb: int = 2048
    max_cpus: float = 2.0
    max_deployments_per_user: int = 10

    stats_interval_seconds: int = 5
    stats_history_points: int = 120
    login_rate_limit: int = 10  # attempts per minute per IP+user

    cors_origins: str = "*"


@lru_cache
def get_settings() -> Settings:
    return Settings()
