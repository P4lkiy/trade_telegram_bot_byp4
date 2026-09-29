from aiogram.enums import ChatType
from aiogram.filters import Filter
from aiogram.types import CallbackQuery, Message

from app.security.admin_access import is_admin_telegram_user_id


class AdminOnly(Filter):
    def __init__(self, allowed_user_ids: frozenset[int]) -> None:
        self.allowed_user_ids = allowed_user_ids

    async def __call__(self, event: Message | CallbackQuery) -> bool:
        telegram_user_id = event.from_user.id if event.from_user is not None else None
        message = event.message if isinstance(event, CallbackQuery) else event
        if message is None or message.chat.type != ChatType.PRIVATE:
            return False

        return is_admin_telegram_user_id(
            telegram_user_id,
            self.allowed_user_ids,
        )
