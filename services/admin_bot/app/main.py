import asyncio

import httpx
from aiogram import Bot, Dispatcher

from app.clients.api_gateway import ApiGatewayClient
from app.clients.media_service import MediaServiceClient
from app.core.config import get_settings
from app.fsm_storage import create_fsm_storage
from app.routers.admin import create_admin_router
from app.security.request_signing import AdminRequestAuth
from app.telegram_updates import TelegramUpdateConsumer


async def main() -> None:
    settings = get_settings()

    async with (
        httpx.AsyncClient(
            base_url=settings.api_gateway_base_url,
            timeout=10.0,
            auth=(
                AdminRequestAuth(
                    settings.admin_bot_request_signing_secret.get_secret_value()
                )
                if settings.admin_bot_request_signing_secret is not None
                else None
            ),
        ) as api_http_client,
        httpx.AsyncClient(
            base_url=settings.media_service_base_url,
            timeout=20.0,
        ) as media_http_client,
    ):
        api_gateway_client = ApiGatewayClient(
            http_client=api_http_client,
            internal_api_secret=(
                settings.admin_bot_internal_api_secret.get_secret_value()
            ),
        )
        media_service_client = MediaServiceClient(
            http_client=media_http_client,
            internal_api_secret=(
                settings.media_service_internal_api_secret.get_secret_value()
            ),
        )

        redis_url = settings.redis_url
        dispatcher = Dispatcher(
            storage=create_fsm_storage(
                redis_url=redis_url.get_secret_value()
                if redis_url is not None
                else None,
                state_ttl_seconds=settings.telegram_fsm_state_ttl_seconds,
            )
        )
        dispatcher.include_router(
            create_admin_router(
                allowed_user_ids=settings.admin_telegram_user_ids,
                api_gateway_client=api_gateway_client,
                media_service_client=media_service_client,
                media_max_images_per_variant=settings.media_max_images_per_variant,
                media_max_image_bytes=settings.media_max_image_bytes,
            ),
        )

        async with Bot(
            token=settings.admin_bot_token.get_secret_value(),
        ) as bot:
            try:
                if settings.app_env == "prod":
                    if redis_url is None:
                        raise RuntimeError(
                            "REDIS_URL is required in production webhook mode"
                        )

                    consumer = TelegramUpdateConsumer(
                        redis_url=redis_url.get_secret_value(),
                        bot_kind="admin",
                        bot=bot,
                        dispatcher=dispatcher,
                    )
                    await consumer.run()
                    return

                await bot.delete_webhook(drop_pending_updates=False)
                await dispatcher.start_polling(
                    bot,
                    allowed_updates=dispatcher.resolve_used_update_types(),
                )
            finally:
                await dispatcher.storage.close()


if __name__ == "__main__":
    asyncio.run(main())
