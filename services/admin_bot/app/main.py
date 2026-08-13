import asyncio

from aiogram import Bot, Dispatcher

from app.core.config import get_settings
from app.routers.admin import create_admin_router


async def main() -> None:
    settings = get_settings()

    if settings.app_env != "dev":
        raise RuntimeError("Polling is permitted only in development")

    dispatcher = Dispatcher()
    dispatcher.include_router(
        create_admin_router(settings.admin_telegram_user_ids),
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
