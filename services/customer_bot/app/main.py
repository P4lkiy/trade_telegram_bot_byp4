import asyncio

import httpx
from aiogram import Bot, Dispatcher

from app.clients.api_gateway import ApiGatewayClient
from app.core.config import get_settings
from app.handlers.start import build_store_menu_button, create_start_router


async def main() -> None:
    settings = get_settings()
    if settings.app_env == "prod":
        raise RuntimeError(
            "Customer Bot webhook mode must be configured before production"
        )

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
        dispatcher = Dispatcher()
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
        await bot.delete_webhook(drop_pending_updates=False)
        await dispatcher.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
