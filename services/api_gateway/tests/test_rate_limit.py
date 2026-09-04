import asyncio
import hashlib
from unittest.mock import AsyncMock

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from redis.exceptions import RedisError

from app.security.rate_limit import (
    RATE_LIMIT_SCRIPT,
    RateLimitResult,
    RedisRateLimiter,
    build_rate_limit_dependency,
)


def test_redis_rate_limiter_uses_an_atomic_counter_and_hashes_identifier() -> None:
    redis = AsyncMock()
    redis.eval.return_value = [3, 42]
    rate_limiter = RedisRateLimiter(redis)

    result = asyncio.run(
        rate_limiter.consume(
            bucket="access-code-redeem",
            identifier="203.0.113.8",
            limit=2,
            window_seconds=60,
        )
    )

    identifier_digest = hashlib.sha256(b"203.0.113.8").hexdigest()
    redis.eval.assert_awaited_once_with(
        RATE_LIMIT_SCRIPT,
        1,
        f"api-rate-limit:access-code-redeem:{identifier_digest}",
        60,
    )
    assert result == RateLimitResult(is_allowed=False, retry_after_seconds=42)


def build_limited_app(rate_limiter: object | None) -> FastAPI:
    app = FastAPI()
    app.state.rate_limiter = rate_limiter
    rate_limit = build_rate_limit_dependency(
        bucket="test",
        limit=2,
        window_seconds=60,
    )

    @app.get("/limited", dependencies=[Depends(rate_limit)])
    async def limited() -> dict[str, bool]:
        return {"ok": True}

    return app


def test_rate_limit_dependency_returns_429_with_retry_after() -> None:
    rate_limiter = AsyncMock()
    rate_limiter.consume.return_value = RateLimitResult(
        is_allowed=False,
        retry_after_seconds=37,
    )
    client = TestClient(build_limited_app(rate_limiter))

    response = client.get("/limited")

    assert response.status_code == 429
    assert response.json() == {"detail": "Too many requests"}
    assert response.headers["retry-after"] == "37"
    rate_limiter.consume.assert_awaited_once()


def test_rate_limit_dependency_fails_closed_when_redis_is_unavailable() -> None:
    rate_limiter = AsyncMock()
    rate_limiter.consume.side_effect = RedisError("Redis unavailable")
    client = TestClient(build_limited_app(rate_limiter))

    response = client.get("/limited")

    assert response.status_code == 503
    assert response.json() == {"detail": "Service temporarily unavailable"}


def test_rate_limit_dependency_allows_requests_when_disabled() -> None:
    client = TestClient(build_limited_app(None))

    response = client.get("/limited")

    assert response.status_code == 200
    assert response.json() == {"ok": True}
