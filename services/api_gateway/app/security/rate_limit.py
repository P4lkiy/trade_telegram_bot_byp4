import hashlib
from dataclasses import dataclass

from fastapi import HTTPException, Request, status
from redis.asyncio import Redis
from redis.exceptions import RedisError


RATE_LIMIT_SCRIPT = """
local current = redis.call('INCR', KEYS[1])
if current == 1 then
    redis.call('EXPIRE', KEYS[1], ARGV[1])
end
return {current, redis.call('TTL', KEYS[1])}
"""


@dataclass(frozen=True)
class RateLimitResult:
    is_allowed: bool
    retry_after_seconds: int


class RedisRateLimiter:
    def __init__(self, redis: Redis) -> None:
        self.redis = redis

    async def consume(
        self,
        *,
        bucket: str,
        identifier: str,
        limit: int,
        window_seconds: int,
    ) -> RateLimitResult:
        identifier_digest = hashlib.sha256(identifier.encode("utf-8")).hexdigest()
        key = f"api-rate-limit:{bucket}:{identifier_digest}"
        current, ttl = await self.redis.eval(
            RATE_LIMIT_SCRIPT,
            1,
            key,
            window_seconds,
        )
        retry_after_seconds = max(int(ttl), 1)

        return RateLimitResult(
            is_allowed=int(current) <= limit,
            retry_after_seconds=retry_after_seconds,
        )


def get_request_client_identifier(request: Request) -> str:
    if request.client is None:
        return "unknown"

    return request.client.host


def build_rate_limit_dependency(
    *,
    bucket: str,
    limit: int,
    window_seconds: int,
):
    async def enforce_rate_limit(request: Request) -> None:
        rate_limiter: RedisRateLimiter | None = getattr(
            request.app.state,
            "rate_limiter",
            None,
        )
        if rate_limiter is None:
            return

        try:
            result = await rate_limiter.consume(
                bucket=bucket,
                identifier=get_request_client_identifier(request),
                limit=limit,
                window_seconds=window_seconds,
            )
        except RedisError as error:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Service temporarily unavailable",
            ) from error

        if not result.is_allowed:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many requests",
                headers={"Retry-After": str(result.retry_after_seconds)},
            )

    return enforce_rate_limit
