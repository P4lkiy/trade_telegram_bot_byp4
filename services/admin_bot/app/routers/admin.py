from aiogram import Router
from aiogram.filters import CommandStart
from aiogram.types import Message

from app.filters.admin import AdminOnly


def create_admin_router(
    allowed_user_ids: frozenset[int],
) -> Router:
    router = Router(name="admin")
    admin_only = AdminOnly(allowed_user_ids)

    router.message.filter(admin_only)
    router.callback_query.filter(admin_only)

    @router.message(CommandStart())
    async def start_admin(message: Message) -> None:
        await message.answer("Admin panel is ready.")

    return router
