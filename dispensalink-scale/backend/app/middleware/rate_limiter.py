"""Redis sliding window rate limiter."""
from fastapi import Request, HTTPException, status
from ..core.redis_client import get_redis

async def rate_limit(request: Request, limit: int, window: int) -> None:
    user_id = getattr(request.state, "user_id", None)
    identifier = user_id or (request.client.host if request.client else "anon")
    key = f"rl:{identifier}:{request.url.path}"
    redis = await get_redis()
    async with redis.pipeline(transaction=True) as pipe:
        try:
            pipe.incr(key)
            pipe.expire(key, window)
            results = await pipe.execute()
            count = results[0]
        except Exception:
            return  # Fail open on Redis error
    if count > limit:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Rate limit exceeded: {limit} req/{window}s",
            headers={"Retry-After": str(window)},
        )
