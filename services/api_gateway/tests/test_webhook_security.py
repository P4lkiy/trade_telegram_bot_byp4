import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.security.webhook import secrets_match


def build_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "customer_bot_token": "customer-bot-token",
        "admin_bot_token": "admin-bot-token",
        "admin_telegram_user_ids": {123},
        "admin_bot_internal_api_secret": "a" * 32,
        "customer_webhook_secret": "c" * 32,
        "admin_webhook_secret": "a" * 32,
        "customer_webhook_path_secret": "p" * 32,
        "admin_webhook_path_secret": "q" * 32,
        "miniapp_session_secret": "m" * 32,
        "mock_payment_webhook_secret": "w" * 32,
        "access_code_hmac_secret": "h" * 32,
        "database_url": "postgresql+asyncpg://user:password@127.0.0.1/test",
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def test_settings_rejects_invalid_telegram_webhook_secret() -> None:
    with pytest.raises(ValidationError, match="Telegram webhook secrets"):
        build_settings(customer_webhook_secret="secret with spaces")


def test_settings_rejects_short_application_secret() -> None:
    with pytest.raises(ValidationError, match="Application secrets"):
        build_settings(miniapp_session_secret="too-short")


def test_secrets_match_rejects_non_ascii_input_without_error() -> None:
    assert not secrets_match("тест", "a" * 32)
