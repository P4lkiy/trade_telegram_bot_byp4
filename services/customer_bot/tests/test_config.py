import pytest
from pydantic import ValidationError

from app.core.config import Settings


def settings_values(miniapp_url: str) -> dict[str, str]:
    return {
        "CUSTOMER_BOT_TOKEN": "test-token",
        "CUSTOMER_BOT_INTERNAL_API_SECRET": "a" * 32,
        "CUSTOMER_MINIAPP_URL": miniapp_url,
    }


def test_settings_accepts_https_miniapp_url() -> None:
    settings = Settings(
        _env_file=None, **settings_values("https://miniapp.example.com")
    )

    assert settings.customer_miniapp_url == "https://miniapp.example.com"


def test_settings_rejects_http_miniapp_url() -> None:
    with pytest.raises(ValidationError, match="valid HTTPS URL"):
        Settings(_env_file=None, **settings_values("http://127.0.0.1:5173"))


def test_settings_requires_redis_for_production_webhook_mode() -> None:
    with pytest.raises(ValidationError, match="REDIS_URL"):
        Settings(
            _env_file=None,
            app_env="prod",
            **settings_values("https://miniapp.example.com"),
        )
