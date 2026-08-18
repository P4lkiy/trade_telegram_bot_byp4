from datetime import UTC

from aiogram import Router, html
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.types import Message

from app.clients.api_gateway import (
    AdminActor,
    ApiGatewayAuthenticationError,
    ApiGatewayClient,
    ApiGatewayResponseError,
    ApiGatewayUnavailableError,
)
from app.filters.admin import AdminOnly


async def handle_create_access_code(
    message: Message,
    api_gateway_client: ApiGatewayClient,
) -> None:
    admin_user = message.from_user

    if admin_user is None:
        return

    try:
        issued_code = await api_gateway_client.create_access_code(
            admin=AdminActor(
                telegram_user_id=admin_user.id,
                telegram_username=admin_user.username,
                first_name=admin_user.first_name,
                last_name=admin_user.last_name,
                language_code=admin_user.language_code,
            ),
        )
    except ApiGatewayAuthenticationError:
        await message.answer(
            "Ошибка авторизации внутреннего API. Проверь настройку сервера.",
        )
        return
    except (ApiGatewayUnavailableError, ApiGatewayResponseError):
        await message.answer(
            "Сервис кодов временно недоступен. Повтори попытку позже.",
        )
        return

    expires_at = issued_code.expires_at.astimezone(UTC)

    await message.answer(
        "Код доступа:\n"
        f"{html.code(issued_code.access_code)}\n"
        f"Действует до: {expires_at:%Y-%m-%d %H:%M UTC}",
        parse_mode=ParseMode.HTML,
    )


def create_admin_router(
    allowed_user_ids: frozenset[int],
    api_gateway_client: ApiGatewayClient,
) -> Router:
    router = Router(name="admin")
    admin_only = AdminOnly(allowed_user_ids)

    router.message.filter(admin_only)
    router.callback_query.filter(admin_only)

    @router.message(CommandStart())
    async def start_admin(message: Message) -> None:
        await message.answer("Панель администратора готова.")

    @router.message(Command("code"))
    async def create_access_code(message: Message) -> None:
        await handle_create_access_code(
            message=message,
            api_gateway_client=api_gateway_client,
        )

    return router
