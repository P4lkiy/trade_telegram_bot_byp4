import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_settings_require_dedicated_database_url_outside_development() -> None:
    with pytest.raises(ValidationError, match="NOTIFICATIONS_DATABASE_URL"):
        Settings(
            app_env="prod",
            admin_bot_token="admin-token",
            customer_bot_token="customer-token",
            database_url="postgresql+asyncpg://api:password@postgres:5432/markjanebot",
        )


def test_settings_uses_dedicated_database_url_in_production() -> None:
    settings = Settings(
        app_env="prod",
        admin_bot_token="admin-token",
        customer_bot_token="customer-token",
        database_url="postgresql+asyncpg://api:password@postgres:5432/markjanebot",
        notifications_database_url=(
            "postgresql://notifications:password@postgres:5432/markjanebot"
        ),
    )

    assert settings.asyncpg_database_url == (
        "postgresql://notifications:password@postgres:5432/markjanebot"
    )
