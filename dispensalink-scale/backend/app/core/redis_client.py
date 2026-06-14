"""
Two-layer cache: L1 = in-process dict, L2 = Redis Cluster.
L1 handles ~95% of medicine/condition reads without hitting Redis.
Redis Cluster handles sessions, rate limits, distributed locks.
"""
import json
from typing import Any, Optional
import redis.asyncio as aioredis
from .config import settings

_redis: Optional[aioredis.Redis] = None


async def get_redis() -> aioredis.Redis:
    global _redis
    if _redis is None:
        _redis = aioredis.from_url(
            settings.REDIS_URL,
            encoding="utf-8",
            decode_responses=True,
            max_connections=settings.REDIS_POOL_SIZE,
        )
    return _redis


class Cache:
    """L1 (in-process) + L2 (Redis) two-level cache."""

    _l1: dict[str, Any] = {}
    _L1_MAX = 5000

    @classmethod
    async def get(cls, key: str) -> Optional[Any]:
        if key in cls._l1:
            return cls._l1[key]
        r = await get_redis()
        raw = await r.get(key)
        if raw:
            val = json.loads(raw)
            cls._put_l1(key, val)
            return val
        return None

    @classmethod
    async def set(cls, key: str, value: Any, ttl: int = 3600) -> None:
        r = await get_redis()
        await r.setex(key, ttl, json.dumps(value, default=str))
        cls._put_l1(key, value)

    @classmethod
    async def delete(cls, key: str) -> None:
        r = await get_redis()
        await r.delete(key)
        cls._l1.pop(key, None)

    @classmethod
    async def invalidate_prefix(cls, prefix: str) -> None:
        r = await get_redis()
        keys = await r.keys(f"{prefix}*")
        if keys:
            await r.delete(*keys)
        cls._l1 = {k: v for k, v in cls._l1.items() if not k.startswith(prefix)}

    @classmethod
    def _put_l1(cls, key: str, value: Any) -> None:
        if len(cls._l1) >= cls._L1_MAX:
            for k in list(cls._l1)[:cls._L1_MAX // 10]:
                del cls._l1[k]
        cls._l1[key] = value
