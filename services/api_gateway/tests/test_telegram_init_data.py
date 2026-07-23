import json
from urllib.parse import urlencode

import pytest

from app.security.telegram_init_data import (
    TelegramInitDataError,
    build_data_check_string,
    calculate_init_data_hash,
    validate_telegram_init_data,
)


BOT_TOKEN = "123456:example-bot-token"
NOW = 1_700_000_000


def build_signed_init_data(fields: dict[str, str]) -> str:
    data = fields.copy()
    data["hash"] = calculate_init_data_hash(
        data_check_string=build_data_check_string(data),
        bot_token=BOT_TOKEN,
    )

    return urlencode(data)


def make_init_data(auth_date: int = NOW) -> str:
    return build_signed_init_data(
        {
            "auth_date": str(auth_date),
            "query_id": "query-1",
            "user": json.dumps(
                {
                    "id": 123,
                    "first_name": "Mark",
                    "username": "mark",
                },
                separators=(",", ":"),
            ),
        }
    )


def test_build_data_check_string_sorts_fields_and_ignores_hash() -> None:
    result = build_data_check_string(
        {
            "z": "last",
            "hash": "ignored",
            "auth_date": "123",
            "user": "{}",
        }
    )

    assert result == "auth_date=123\nuser={}\nz=last"


def test_validate_telegram_init_data_accepts_valid_data() -> None:
    result = validate_telegram_init_data(
        init_data=make_init_data(),
        bot_token=BOT_TOKEN,
        now=NOW,
    )

    assert result.user["id"] == 123
    assert result.data["query_id"] == "query-1"


def test_validate_telegram_init_data_rejects_tampered_data() -> None:
    tampered_init_data = make_init_data().replace(
        "query_id=query-1",
        "query_id=query-2",
    )

    with pytest.raises(TelegramInitDataError, match="Invalid init data hash"):
        validate_telegram_init_data(
            init_data=tampered_init_data,
            bot_token=BOT_TOKEN,
            now=NOW,
        )


def test_validate_telegram_init_data_rejects_expired_data() -> None:
    with pytest.raises(TelegramInitDataError, match="has expired"):
        validate_telegram_init_data(
            init_data=make_init_data(auth_date=NOW - 901),
            bot_token=BOT_TOKEN,
            now=NOW,
        )


def test_validate_telegram_init_data_rejects_future_data() -> None:
    with pytest.raises(TelegramInitDataError, match="from the future"):
        validate_telegram_init_data(
            init_data=make_init_data(auth_date=NOW + 31),
            bot_token=BOT_TOKEN,
            now=NOW,
        )


def test_validate_telegram_init_data_rejects_duplicate_fields() -> None:
    duplicate_init_data = f"{make_init_data()}&auth_date={NOW}"

    with pytest.raises(TelegramInitDataError, match="Duplicate init data field"):
        validate_telegram_init_data(
            init_data=duplicate_init_data,
            bot_token=BOT_TOKEN,
            now=NOW,
        )
