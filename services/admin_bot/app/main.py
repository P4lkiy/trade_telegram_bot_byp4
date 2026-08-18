import asyncio

import httpx
from aiogram import Bot, Dispatcher

from app.clients.api_gateway import ApiGatewayClient
from app.core.config import get_settings
from app.routers.admin import create_admin_router


async def main() -> None:
    settings = get_settings()

    if settings.app_env != "dev":
        raise RuntimeError("Polling is permitted only in development")

    async with httpx.AsyncClient(
        base_url=settings.api_gateway_base_url,
        timeout=10.0,
    ) as http_client:
        api_gateway_client = ApiGatewayClient(
            http_client=http_client,
            internal_api_secret=(
                settings.admin_bot_internal_api_secret.get_secret_value()
            ),
        )

        dispatcher = Dispatcher()
        dispatcher.include_router(
            create_admin_router(
                allowed_user_ids=settings.admin_telegram_user_ids,
                api_gateway_client=api_gateway_client,
            ),
        )

        async with Bot(
            token=settings.admin_bot_token.get_secret_value(),
        ) as bot:
            await dispatcher.start_polling(
                bot,
                allowed_updates=dispatcher.resolve_used_update_types(),
            )


if __name__ == "__main__":
    asyncio.run(main())
