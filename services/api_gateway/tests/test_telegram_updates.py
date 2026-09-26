import asyncio
import json
from unittest.mock import AsyncMock

import pytest

from app.services.telegram_updates import (
    UPDATE_DEDUPLICATION_LUA,
    TelegramUpdateError,
    TelegramUpdatePublisher,
    extract_update_id,
)


def test_publisher_stores_update_and_deduplicates_it_atomically() -> None:
    redis = AsyncMock()
    redis.eval.return_value = 1
    publisher = TelegramUpdatePublisher(
        redis=redis,
        deduplication_ttl_seconds=172800,
    )

    is_new = asyncio.run(
        publisher.publish(
            bot_kind="customer",
            payload={"update_id": 42, "message": {"text": "hello"}},
        )
    )

    assert is_new is True
    redis.eval.assert_awaited_once_with(
        UPDATE_DEDUPLICATION_LUA,
        2,
        "telegram-updates:dedup:customer:42",
        "telegram-updates:customer",
        json.dumps(
            {"update_id": 42, "message": {"text": "hello"}},
            separators=(",", ":"),
            ensure_ascii=False,
        ),
        172800,
    )


@pytest.mark.parametrize("payload", [{}, {"update_id": -1}, {"update_id": True}])
def test_extract_update_id_rejects_invalid_updates(payload: dict[str, object]) -> None:
    with pytest.raises(TelegramUpdateError):
        extract_update_id(payload)
