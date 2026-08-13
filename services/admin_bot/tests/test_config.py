import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_settings_loads_admin_allowlist_from_env_file(tmp_path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "ADMIN_BOT_TOKEN=test-token\nADMIN_TELEGRAM_USER_IDS=[123, 456]\n",
        encoding="utf-8",
    )

    settings = Settings(_env_file=env_file)

    assert settings.admin_bot_token.get_secret_value() == "test-token"
    assert settings.admin_telegram_user_ids == frozenset({123, 456})


@pytest.mark.parametrize("admin_telegram_user_ids", [[], [0], [-1]])
def test_settings_rejects_invalid_admin_allowlist(
    admin_telegram_user_ids: list[int],
) -> None:
    with pytest.raises(ValidationError):
        Settings(
            admin_bot_token="test-token",
            admin_telegram_user_ids=admin_telegram_user_ids,
        )
