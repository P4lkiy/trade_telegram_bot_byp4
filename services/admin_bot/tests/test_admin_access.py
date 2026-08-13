import pytest

from app.security.admin_access import is_admin_telegram_user_id


@pytest.mark.parametrize(
    ("telegram_user_id", "expected"),
    [
        (123, True),
        (456, False),
        (None, False),
    ],
)
def test_is_admin_telegram_user_id(
    telegram_user_id: int | None,
    expected: bool,
) -> None:
    allowed_user_ids = frozenset({123})

    assert (
        is_admin_telegram_user_id(
            telegram_user_id,
            allowed_user_ids,
        )
        is expected
    )
