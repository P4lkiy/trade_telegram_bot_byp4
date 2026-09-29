import pytest
from pydantic import ValidationError

from app.core.config import Settings

TEST_INTERNAL_API_SECRET = "test-admin-bot-internal-secret-123456"


def test_settings_loads_admin_allowlist_from_env_file(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for variable_name in (
        "ADMIN_BOT_TOKEN",
        "ADMIN_TELEGRAM_USER_IDS",
        "ADMIN_BOT_INTERNAL_API_SECRET",
        "API_GATEWAY_BASE_URL",
        "MEDIA_SERVICE_BASE_URL",
        "MEDIA_SERVICE_INTERNAL_API_SECRET",
    ):
        monkeypatch.delenv(variable_name, raising=False)

    env_file = tmp_path / ".env"
    env_file.write_text(
        "ADMIN_BOT_TOKEN=test-token\n"
        "ADMIN_TELEGRAM_USER_IDS=[123, 456]\n"
        f"ADMIN_BOT_INTERNAL_API_SECRET={TEST_INTERNAL_API_SECRET}\n"
        "API_GATEWAY_BASE_URL=http://api.local:8000\n"
        "MEDIA_SERVICE_BASE_URL=http://media.local:8001\n"
        f"MEDIA_SERVICE_INTERNAL_API_SECRET={TEST_INTERNAL_API_SECRET}\n",
        encoding="utf-8",
    )

    settings = Settings(_env_file=env_file)

    assert settings.admin_bot_token.get_secret_value() == "test-token"
    assert settings.admin_telegram_user_ids == frozenset({123, 456})
    assert (
        settings.admin_bot_internal_api_secret.get_secret_value()
        == TEST_INTERNAL_API_SECRET
    )
    assert settings.api_gateway_base_url == "http://api.local:8000"
    assert settings.media_service_base_url == "http://media.local:8001"
    assert settings.media_max_images_per_variant == 8


@pytest.mark.parametrize("admin_telegram_user_ids", [[], [0], [-1]])
def test_settings_rejects_invalid_admin_allowlist(
    admin_telegram_user_ids: list[int],
) -> None:
    with pytest.raises(ValidationError):
        Settings(
            admin_bot_token="test-token",
            admin_telegram_user_ids=admin_telegram_user_ids,
            admin_bot_internal_api_secret=TEST_INTERNAL_API_SECRET,
            media_service_internal_api_secret=TEST_INTERNAL_API_SECRET,
        )


def test_settings_rejects_short_internal_api_secret() -> None:
    with pytest.raises(ValidationError):
        Settings(
            admin_bot_token="test-token",
            admin_telegram_user_ids=[123],
            admin_bot_internal_api_secret="too-short",
            media_service_internal_api_secret=TEST_INTERNAL_API_SECRET,
        )


def test_settings_requires_redis_for_production_webhook_mode() -> None:
    with pytest.raises(ValidationError, match="REDIS_URL"):
        Settings(
            _env_file=None,
            app_env="prod",
            admin_bot_token="test-token",
            admin_telegram_user_ids=[123],
            admin_bot_internal_api_secret=TEST_INTERNAL_API_SECRET,
            media_service_internal_api_secret=TEST_INTERNAL_API_SECRET,
        )


def test_settings_requires_request_signing_in_production() -> None:
    with pytest.raises(ValidationError, match="request signing secret"):
        Settings(
            _env_file=None,
            app_env="prod",
            redis_url="redis://127.0.0.1:6380/0",
            admin_bot_token="test-token",
            admin_telegram_user_ids=[123],
            admin_bot_internal_api_secret=TEST_INTERNAL_API_SECRET,
            media_service_internal_api_secret=TEST_INTERNAL_API_SECRET,
        )


def test_settings_rejects_reused_admin_signing_secret() -> None:
    with pytest.raises(ValidationError, match="must differ"):
        Settings(
            _env_file=None,
            admin_bot_token="test-token",
            admin_telegram_user_ids=[123],
            admin_bot_internal_api_secret=TEST_INTERNAL_API_SECRET,
            admin_bot_request_signing_secret=TEST_INTERNAL_API_SECRET,
            media_service_internal_api_secret=TEST_INTERNAL_API_SECRET,
            redis_url="redis://127.0.0.1:6380/0",
        )
