import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from aiogram.enums import ChatType
from aiogram.types import CallbackQuery, Chat, Message, User

from app.filters.admin import AdminOnly


@pytest.mark.parametrize(
    ("telegram_user_id", "expected"),
    [
        (123, True),
        (456, False),
        (None, False),
    ],
)
def test_admin_only_filter(
    telegram_user_id: int | None,
    expected: bool,
) -> None:
    from_user = (
        SimpleNamespace(id=telegram_user_id) if telegram_user_id is not None else None
    )
    event = SimpleNamespace(
        from_user=from_user,
        chat=SimpleNamespace(type=ChatType.PRIVATE),
    )
    admin_only = AdminOnly(frozenset({123}))

    assert asyncio.run(admin_only(event)) is expected


def test_admin_is_rejected_in_group_chat() -> None:
    event = SimpleNamespace(
        from_user=SimpleNamespace(id=123),
        chat=SimpleNamespace(type=ChatType.SUPERGROUP),
    )
    assert asyncio.run(AdminOnly(frozenset({123}))(event)) is False


def test_admin_callback_in_group_is_rejected() -> None:
    admin = User(id=123, is_bot=False, first_name="Admin")
    callback = CallbackQuery(
        id="callback-1",
        from_user=admin,
        chat_instance="group-1",
        message=Message(
            message_id=1,
            date=datetime.now(UTC),
            chat=Chat(id=-123, type=ChatType.SUPERGROUP, title="Group"),
        ),
        data="admin:main",
    )

    assert asyncio.run(AdminOnly(frozenset({123}))(callback)) is False
