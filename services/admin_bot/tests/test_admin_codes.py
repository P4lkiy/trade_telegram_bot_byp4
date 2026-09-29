from datetime import UTC, datetime
from uuid import UUID

from app.clients.api_gateway import AccessCodeRecord
from app.routers.admin_codes import code_record_keyboard


def test_expired_unused_code_can_still_be_revoked() -> None:
    code_id = UUID("00000000-0000-0000-0000-000000000002")
    record = AccessCodeRecord(
        id=code_id,
        status="active",
        created_at=datetime(2019, 1, 1, tzinfo=UTC),
        expires_at=datetime(2020, 1, 1, tzinfo=UTC),
        redeemed_at=None,
        revoked_at=None,
        redeemed_by_telegram_user_id=None,
    )

    callbacks = [
        button.callback_data
        for row in code_record_keyboard(record).inline_keyboard
        for button in row
    ]

    assert f"ad:c:r:{code_id}" in callbacks
