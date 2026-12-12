import logging
from typing import Protocol

import redis

from app.config import Settings

logger = logging.getLogger(__name__)


class DedupPort(Protocol):
    def acquire_hash_lock(self, file_hash: str, ttl_seconds: int = 3600) -> bool: ...
    def release_hash_lock(self, file_hash: str) -> None: ...


class NoOpDedupAdapter:
    """Fallback when Redis is absent in local unit tests; PostgreSQL UNIQUE enforces safety."""

    def acquire_hash_lock(self, file_hash: str, ttl_seconds: int = 3600) -> bool:
        return True

    def release_hash_lock(self, file_hash: str) -> None:
        return None


class RedisDedupAdapter:
    def __init__(self, redis_url: str) -> None:
        self.client = redis.Redis.from_url(redis_url, decode_responses=True, socket_timeout=2.0)

    def acquire_hash_lock(self, file_hash: str, ttl_seconds: int = 3600) -> bool:
        key = f"reconflow:dedup:{file_hash}"
        try:
            acquired = self.client.set(key, "1", nx=True, ex=ttl_seconds)
            return bool(acquired)
        except redis.RedisError as exc:
            logger.warning("Redis dedup unavailable, delegating to DB constraint: %s", exc)
            return True

    def release_hash_lock(self, file_hash: str) -> None:
        key = f"reconflow:dedup:{file_hash}"
        try:
            self.client.delete(key)
        except redis.RedisError as exc:
            logger.warning("Redis dedup release failed: %s", exc)


def build_dedup_port(settings: Settings) -> DedupPort:
    if settings.redis_url.strip():
        return RedisDedupAdapter(settings.redis_url)
    return NoOpDedupAdapter()
