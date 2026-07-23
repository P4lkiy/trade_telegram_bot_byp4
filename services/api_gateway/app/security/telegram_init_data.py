import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qsl


class TelegramInitDataError(ValueError):
    pass


@dataclass(frozen=True)
class ValidatedTelegramInitData:
    data: dict[str, str]
    user: dict[str, Any]


def parse_init_data(init_data: str) -> dict[str, str]:
    if not init_data:
        raise TelegramInitDataError("Init data is empty")

    try:
        pairs = parse_qsl(
            init_data,
            keep_blank_values=True,
            strict_parsing=True,
        )
    except ValueError as error:
        raise TelegramInitDataError("Malformed init data") from error

    data: dict[str, str] = {}

    for key, value in pairs:
        if key in data:
            raise TelegramInitDataError(f"Duplicate init data field: {key}")

        data[key] = value

    if not data.get("hash"):
        raise TelegramInitDataError("Missing init data hash")

    return data


def build_data_check_string(data: dict[str, str]) -> str:
    return "\n".join(
        f"{key}={value}" for key, value in sorted(data.items()) if key != "hash"
    )


def calculate_init_data_hash(
    data_check_string: str,
    bot_token: str,
) -> str:
    secret_key = hmac.new(
        key=b"WebAppData",
        msg=bot_token.encode(),
        digestmod=hashlib.sha256,
    ).digest()

    return hmac.new(
        key=secret_key,
        msg=data_check_string.encode(),
        digestmod=hashlib.sha256,
    ).hexdigest()


def validate_telegram_init_data(
    init_data: str,
    bot_token: str,
    max_age_seconds: int = 900,
    max_future_skew_seconds: int = 30,
    now: int | None = None,
) -> ValidatedTelegramInitData:
    if max_age_seconds <= 0:
        raise ValueError("max_age_seconds must be positive")

    data = parse_init_data(init_data)
    expected_hash = calculate_init_data_hash(
        data_check_string=build_data_check_string(data),
        bot_token=bot_token,
    )

    if not hmac.compare_digest(data["hash"], expected_hash):
        raise TelegramInitDataError("Invalid init data hash")

    try:
        auth_date = int(data["auth_date"])
    except KeyError as error:
        raise TelegramInitDataError("Missing auth_date") from error
    except ValueError as error:
        raise TelegramInitDataError("Invalid auth_date") from error

    current_time = int(time.time()) if now is None else now

    if auth_date > current_time + max_future_skew_seconds:
        raise TelegramInitDataError("Init data is from the future")

    if current_time - auth_date > max_age_seconds:
        raise TelegramInitDataError("Init data has expired")

    raw_user = data.get("user")

    if raw_user is None:
        raise TelegramInitDataError("Missing Telegram user")

    try:
        user = json.loads(raw_user)
    except json.JSONDecodeError as error:
        raise TelegramInitDataError("Invalid Telegram user") from error

    if not isinstance(user, dict):
        raise TelegramInitDataError("Invalid Telegram user")

    user_id = user.get("id")

    if isinstance(user_id, bool) or not isinstance(user_id, int) or user_id <= 0:
        raise TelegramInitDataError("Invalid Telegram user id")

    return ValidatedTelegramInitData(data=data, user=user)
