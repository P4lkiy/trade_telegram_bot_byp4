import asyncio
from types import SimpleNamespace

import pytest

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
    event = SimpleNamespace(from_user=from_user)
    admin_only = AdminOnly(frozenset({123}))

    assert asyncio.run(admin_only(event)) is expected
