"""Redis-backed store for stats history and rate limiting.

Falls back to in-process memory if Redis is unreachable, so the API keeps working
(history is simply not shared between workers / lost on restart in that case).
"""
import json
import logging
import time
from collections import defaultdict, deque

import redis

from .config import get_settings

log = logging.getLogger("scp.store")


class Store:
    def __init__(self, url: str):
        self._mem_lists: dict[str, deque] = defaultdict(lambda: deque(maxlen=500))
        self._mem_hits: dict[str, list[float]] = defaultdict(list)
        self.r = None
        if url:
            try:
                client = redis.Redis.from_url(url, socket_connect_timeout=1.5, socket_timeout=1.5, decode_responses=True)
                client.ping()
                self.r = client
            except Exception as exc:  # noqa: BLE001
                log.warning("Redis unavailable (%s) - using in-memory fallback", exc)

    @property
    def backend(self) -> str:
        return "redis" if self.r else "memory"

    def push_sample(self, deployment_id: int, sample: dict) -> None:
        key, n = f"scp:stats:{deployment_id}", get_settings().stats_history_points
        if self.r:
            try:
                pipe = self.r.pipeline()
                pipe.rpush(key, json.dumps(sample))
                pipe.ltrim(key, -n, -1)
                pipe.expire(key, 3600)
                pipe.execute()
                return
            except redis.RedisError:
                pass
        self._mem_lists[key].append(sample)

    def samples(self, deployment_id: int, limit: int = 60) -> list[dict]:
        key = f"scp:stats:{deployment_id}"
        if self.r:
            try:
                return [json.loads(x) for x in self.r.lrange(key, -limit, -1)]
            except redis.RedisError:
                pass
        return list(self._mem_lists[key])[-limit:]

    def clear(self, deployment_id: int) -> None:
        key = f"scp:stats:{deployment_id}"
        self._mem_lists.pop(key, None)
        if self.r:
            try:
                self.r.delete(key)
            except redis.RedisError:
                pass

    def hit(self, key: str, limit: int, window: int = 60) -> bool:
        """Record an attempt. Returns False when the limit is exceeded."""
        if self.r:
            try:
                k = f"scp:rl:{key}"
                n = self.r.incr(k)
                if n == 1:
                    self.r.expire(k, window)
                return n <= limit
            except redis.RedisError:
                pass
        now = time.time()
        hits = [t for t in self._mem_hits[key] if now - t < window]
        hits.append(now)
        self._mem_hits[key] = hits
        return len(hits) <= limit


_store: Store | None = None


def get_store() -> Store:
    global _store
    if _store is None:
        _store = Store(get_settings().redis_url)
    return _store
