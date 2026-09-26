import asyncio

import httpx
from aiogram import Bot, Dispatcher

from app.clients.api_gateway import ApiGatewayClient
from app.core.config import get_settings
from app.fsm_storage import create_fsm_storage
from app.handlers.start import build_store_menu_button, create_start_router
from app.telegram_updates import TelegramUpdateConsumer


async def main() -> None:
    settings = get_settings()

    async with (
        Bot(token=settings.customer_bot_token.get_secret_value()) as bot,
        httpx.AsyncClient(
            base_url=settings.api_gateway_base_url,
            timeout=10,
        ) as http_client,
    ):
        await bot.set_chat_menu_button(
            menu_button=build_store_menu_button(settings.customer_miniapp_url),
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
        api_client = ApiGatewayClient(
            http_client=http_client,
            internal_api_secret=(
                settings.customer_bot_internal_api_secret.get_secret_value()
            ),
        )
        dispatcher.include_router(
            create_start_router(
                api_client=api_client,
                miniapp_url=settings.customer_miniapp_url,
            )
        )
        try:
            if settings.app_env == "prod":
                if redis_url is None:
                    raise RuntimeError(
                        "REDIS_URL is required in production webhook mode"
                    )

                consumer = TelegramUpdateConsumer(
                    redis_url=redis_url.get_secret_value(),
                    bot_kind="customer",
                    bot=bot,
                    dispatcher=dispatcher,
                )
                await consumer.run()
                return

            await bot.delete_webhook(drop_pending_updates=False)
            await dispatcher.start_polling(bot)
        finally:
            await dispatcher.storage.close()


if __name__ == "__main__":
    asyncio.run(main())
