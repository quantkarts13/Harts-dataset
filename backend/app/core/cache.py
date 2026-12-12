"""Redis caching, session revocation, and task-queue state with automatic in-memory fallback."""

from __future__ import annotations

import json
import time
from typing import Any

import redis

from .config import settings


class CacheManager:
    """Uses Redis when reachable and falls back cleanly to in-memory TTL storage."""

    def __init__(self, redis_url: str) -> None:
        self.redis_url = redis_url
        self._client: redis.Redis | None = None
        self._memory: dict[str, tuple[float | None, str]] = {}
        self._mode: str = "uninitialized"

    def _get_client(self) -> redis.Redis | None:
        if self._client is not None:
            return self._client
        try:
            client = redis.Redis.from_url(
                self.redis_url,
                decode_responses=True,
                socket_connect_timeout=0.5,
                socket_timeout=0.5,
            )
            client.ping()
            self._client = client
            self._mode = "redis"
            return self._client
        except Exception:
            self._mode = "in_memory_fallback"
            return None

    def health(self) -> dict[str, Any]:
        client = self._get_client()
        if client is not None:
            try:
                client.ping()
                return {"backend": "redis", "status": "connected", "url": self.redis_url}
            except Exception:
                self._client = None
        return {
            "backend": "in_memory_fallback",
            "status": "fallback_active",
            "note": "Redis server not reachable; using process-local TTL cache.",
        }

    def get_json(self, key: str) -> Any | None:
        client = self._get_client()
        if client is not None:
            try:
                raw = client.get(key)
                return json.loads(raw) if raw else None
            except Exception:
                pass
        entry = self._memory.get(key)
        if not entry:
            return None
        expires_at, raw = entry
        if expires_at is not None and time.time() > expires_at:
            self._memory.pop(key, None)
            return None
        return json.loads(raw)

    def set_json(self, key: str, value: Any, ttl_seconds: int = 120) -> None:
        raw = json.dumps(value, default=str)
        client = self._get_client()
        if client is not None:
            try:
                client.setex(key, ttl_seconds, raw)
                return
            except Exception:
                pass
        self._memory[key] = (time.time() + ttl_seconds, raw)

    def delete(self, key: str) -> None:
        client = self._get_client()
        if client is not None:
            try:
                client.delete(key)
            except Exception:
                pass
        self._memory.pop(key, None)

    def delete_prefix(self, prefix: str) -> None:
        client = self._get_client()
        if client is not None:
            try:
                keys = list(client.scan_iter(match=f"{prefix}*"))
                if keys:
                    client.delete(*keys)
            except Exception:
                pass
        for k in [k for k in self._memory if k.startswith(prefix)]:
            self._memory.pop(k, None)

    def set_task_state(self, task_id: str, state: dict[str, Any], ttl_seconds: int = 3600) -> None:
        self.set_json(f"task_state:{task_id}", state, ttl_seconds=ttl_seconds)

    def get_task_state(self, task_id: str) -> dict[str, Any] | None:
        return self.get_json(f"task_state:{task_id}")


cache = CacheManager(settings.REDIS_URL)

