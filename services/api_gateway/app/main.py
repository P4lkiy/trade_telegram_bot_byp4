from contextlib import asynccontextmanager

from fastapi import FastAPI
from redis.asyncio import Redis
from redis.exceptions import RedisError
from starlette.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api.access_codes import router as access_codes_router
from app.api.admin_products import router as admin_products_router
from app.api.admin_profile import router as admin_profile_router
from app.api.auth import router as auth_router
from app.api.delivery_methods import router as delivery_methods_router
from app.api.me import router as me_router
from app.api.admin_delivery_methods import router as admin_delivery_methods_router
from app.api.orders import router as orders_router
from app.api.order_history import router as order_history_router
from app.api.payment_webhooks import router as payment_webhooks_router
from app.api.webhooks import router as webhooks_router
from app.api.admin_access_codes import router as admin_access_codes_router
from app.api.admin_users import router as admin_users_router
from app.api.admin_orders import router as admin_orders_router
from app.api.admin_analytics import router as admin_analytics_router
from app.api.catalog import router as catalog_router
from app.api.carts import router as carts_router
from app.api.customer_users import router as customer_users_router
from app.core.config import settings
from app.middleware.request_size import RequestBodySizeLimitMiddleware
from app.security.rate_limit import RedisRateLimiter
from app.services.telegram_updates import TelegramUpdatePublisher


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.rate_limiter = None
    app.state.telegram_update_publisher = None
    app.state.admin_request_nonce_redis = None
    redis: Redis | None = None

    if (
        settings.rate_limit_enabled
        or settings.app_env == "prod"
        or settings.admin_bot_request_signing_secret is not None
    ):
        if settings.redis_url is None:
            raise RuntimeError("Telegram webhook delivery requires REDIS_URL")

        redis = Redis.from_url(
            settings.redis_url,
            encoding="utf-8",
            decode_responses=True,
        )
        try:
            await redis.ping()
        except RedisError as error:
            await redis.aclose()
            raise RuntimeError(
                "Redis connection for webhook delivery failed"
            ) from error

        app.state.rate_limiter = RedisRateLimiter(redis)
        app.state.admin_request_nonce_redis = redis
        app.state.telegram_update_publisher = TelegramUpdatePublisher(
            redis=redis,
            deduplication_ttl_seconds=settings.telegram_update_deduplication_ttl_seconds,
        )

    try:
        yield
    finally:
        if redis is not None:
            await redis.aclose()


app = FastAPI(title=settings.app_name, lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.miniapp_allowed_origins),
    allow_credentials=False,
    allow_methods=["DELETE", "GET", "OPTIONS", "PATCH", "POST", "PUT"],
    allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
    max_age=600,
)
app.add_middleware(
    RequestBodySizeLimitMiddleware,
    max_body_bytes=settings.max_request_body_bytes,
)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(settings.allowed_hosts))
app.include_router(webhooks_router)
app.include_router(auth_router)
app.include_router(delivery_methods_router)
app.include_router(me_router)
app.include_router(access_codes_router)
app.include_router(customer_users_router)
app.include_router(admin_products_router)
app.include_router(admin_profile_router)
app.include_router(admin_delivery_methods_router)
app.include_router(admin_access_codes_router)
app.include_router(admin_users_router)
app.include_router(admin_orders_router)
app.include_router(admin_analytics_router)
app.include_router(catalog_router)
app.include_router(carts_router)
app.include_router(orders_router)
app.include_router(order_history_router)
app.include_router(payment_webhooks_router)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "env": settings.app_env}
