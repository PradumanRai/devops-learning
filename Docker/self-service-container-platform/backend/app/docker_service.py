"""Thin wrapper around the Docker Engine API (docker SDK).

All container lifecycle operations go through this class so the rest of the app
(and the tests) never touch the Docker SDK directly.
"""
import logging
from typing import Iterator

import docker
from docker.errors import APIError, ImageNotFound, NotFound

from .config import get_settings

log = logging.getLogger("scp.docker")
LABEL = "scp.managed"


class DockerError(Exception):
    pass


class DockerService:
    def __init__(self):
        self._client = None

    @property
    def client(self):
        # Created lazily so the API can boot (and report "docker: false") without a daemon.
        if self._client is None:
            self._client = docker.from_env()
        return self._client

    # --- helpers -----------------------------------------------------------------
    def ping(self) -> bool:
        try:
            return bool(self.client.ping())
        except Exception:  # noqa: BLE001
            self._client = None
            return False

    def _ensure_network(self) -> str:
        name = get_settings().docker_network
        try:
            self.client.networks.get(name)
        except NotFound:
            self.client.networks.create(name, driver="bridge", labels={LABEL: "true"})
        return name

    def used_host_ports(self) -> set[int]:
        ports: set[int] = set()
        for c in self.client.containers.list(all=True):
            for bindings in (c.attrs.get("HostConfig", {}).get("PortBindings") or {}).values():
                for b in bindings or []:
                    try:
                        ports.add(int(b.get("HostPort")))
                    except (TypeError, ValueError):
                        pass
        return ports

    # --- lifecycle ---------------------------------------------------------------
    def deploy(self, *, name: str, image: str, env: dict, host_port: int | None, container_port: int | None,
               memory_mb: int, cpus: float, labels: dict) -> str:
        try:
            try:
                self.client.images.get(image)
            except ImageNotFound:
                log.info("pulling %s", image)
                self.client.images.pull(image)
            ports = {f"{container_port}/tcp": host_port} if container_port and host_port else None
            container = self.client.containers.run(
                image,
                name=f"scp-{name}",
                detach=True,
                environment=env,
                ports=ports,
                mem_limit=f"{memory_mb}m",
                nano_cpus=int(cpus * 1e9),
                network=self._ensure_network(),
                labels={LABEL: "true", **labels},
                restart_policy={"Name": "unless-stopped"},
                security_opt=["no-new-privileges:true"],
            )
            return container.id
        except (APIError, docker.errors.DockerException) as exc:
            raise DockerError(getattr(exc, "explanation", None) or str(exc)) from exc

    def _get(self, container_id: str):
        try:
            return self.client.containers.get(container_id)
        except NotFound as exc:
            raise DockerError("container no longer exists") from exc

    def start(self, cid: str) -> None:
        self._act(cid, "start")

    def stop(self, cid: str) -> None:
        self._act(cid, "stop")

    def restart(self, cid: str) -> None:
        self._act(cid, "restart")

    def _act(self, cid: str, action: str) -> None:
        try:
            getattr(self._get(cid), action)(**({"timeout": 10} if action != "start" else {}))
        except APIError as exc:
            raise DockerError(exc.explanation or str(exc)) from exc

    def remove(self, cid: str) -> None:
        try:
            self._get(cid).remove(force=True, v=True)
        except DockerError:
            pass  # already gone
        except APIError as exc:
            raise DockerError(exc.explanation or str(exc)) from exc

    def status(self, cid: str) -> str:
        """running | stopped | missing"""
        try:
            c = self.client.containers.get(cid)
        except NotFound:
            return "missing"
        return "running" if c.status == "running" else "stopped"

    # --- observability -----------------------------------------------------------
    def logs(self, cid: str, tail: int = 200) -> str:
        return self._get(cid).logs(tail=tail, timestamps=True).decode("utf-8", "replace")

    def stream_logs(self, cid: str, tail: int = 100):
        """Returns a closable iterator of raw log lines (bytes)."""
        return self._get(cid).logs(stream=True, follow=True, tail=tail, timestamps=True)

    def stats(self, cid: str) -> dict | None:
        try:
            s = self._get(cid).stats(stream=False)
        except (DockerError, APIError):
            return None
        try:
            cpu = s["cpu_stats"]; pre = s["precpu_stats"]
            cpu_delta = cpu["cpu_usage"]["total_usage"] - pre["cpu_usage"]["total_usage"]
            sys_delta = cpu.get("system_cpu_usage", 0) - pre.get("system_cpu_usage", 0)
            ncpu = cpu.get("online_cpus") or len(cpu["cpu_usage"].get("percpu_usage") or [1])
            cpu_pct = (cpu_delta / sys_delta) * ncpu * 100.0 if sys_delta > 0 and cpu_delta >= 0 else 0.0
            mem = s["memory_stats"]
            cache = (mem.get("stats") or {}).get("inactive_file", (mem.get("stats") or {}).get("cache", 0))
            usage = max(mem.get("usage", 0) - cache, 0)
            nets = (s.get("networks") or {}).values()
            return {
                "cpu_percent": round(cpu_pct, 2),
                "memory_bytes": usage,
                "memory_limit": mem.get("limit", 0),
                "net_rx": sum(n["rx_bytes"] for n in nets),
                "net_tx": sum(n["tx_bytes"] for n in nets),
            }
        except (KeyError, TypeError, ZeroDivisionError):
            return None


_service: DockerService | None = None


def get_docker() -> DockerService:
    global _service
    if _service is None:
        _service = DockerService()
    return _service
