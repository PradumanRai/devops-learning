import itertools
import os
import tempfile

_db = os.path.join(tempfile.mkdtemp(), "test.db")
os.environ.update(DATABASE_URL=f"sqlite:///{_db}", REDIS_URL="", STATS_INTERVAL_SECONDS="0",
                  ADMIN_USERNAME="admin", ADMIN_PASSWORD="admin12345", JWT_SECRET="test-secret")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import docker_service  # noqa: E402
from app.docker_service import DockerError  # noqa: E402


class FakeDocker:
    """In-memory stand-in for DockerService."""
    def __init__(self):
        self.containers: dict[str, dict] = {}
        self._ids = itertools.count(1)
        self.fail_images: set[str] = set()
        self.ports: set[int] = set()

    def ping(self): return True
    def used_host_ports(self): return set(self.ports)

    def deploy(self, *, name, image, env, host_port, container_port, memory_mb, cpus, labels):
        if image in self.fail_images:
            raise DockerError(f"pull access denied for {image}")
        cid = f"c{next(self._ids):04d}"
        self.containers[cid] = {"state": "running", "name": name, "env": env, "port": host_port}
        return cid

    def _c(self, cid):
        if cid not in self.containers:
            raise DockerError("container no longer exists")
        return self.containers[cid]

    def start(self, cid): self._c(cid)["state"] = "running"
    def stop(self, cid): self._c(cid)["state"] = "stopped"
    def restart(self, cid): self._c(cid)["state"] = "running"
    def remove(self, cid): self.containers.pop(cid, None)
    def status(self, cid): return self.containers[cid]["state"] if cid in self.containers else "missing"
    def logs(self, cid, tail=200): self._c(cid); return "2026-01-01T00:00:00Z hello\n2026-01-01T00:00:01Z world\n"
    def stream_logs(self, cid, tail=100):
        self._c(cid)
        class S(list):
            def close(self): pass
        return S([b"line one\n", b"line two\n"])
    def stats(self, cid):
        self._c(cid)
        return {"cpu_percent": 3.5, "memory_bytes": 52_428_800, "memory_limit": 268_435_456, "net_rx": 100, "net_tx": 200}


@pytest.fixture(scope="session")
def fake():
    f = FakeDocker()
    docker_service._service = f
    return f


@pytest.fixture(scope="session")
def client(fake):
    from app.main import app
    with TestClient(app) as c:
        yield c


def _login(client, username, password):
    r = client.post("/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="session")
def admin(client):
    return _login(client, "admin", "admin12345")


def make_user(client, admin, name, role):
    client.post("/auth/register", json={"username": name, "password": "password123"})
    uid = next(u["id"] for u in client.get("/users", headers=admin).json() if u["username"] == name)
    client.patch(f"/users/{uid}", json={"role": role}, headers=admin)
    return _login(client, name, "password123")


@pytest.fixture(scope="session")
def dev(client, admin): return make_user(client, admin, "alice", "developer")
@pytest.fixture(scope="session")
def dev2(client, admin): return make_user(client, admin, "bob", "developer")
@pytest.fixture(scope="session")
def viewer(client, admin): return make_user(client, admin, "vera", "viewer")
