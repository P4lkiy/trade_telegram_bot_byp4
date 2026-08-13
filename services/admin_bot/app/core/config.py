from functools import lru_cache

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: str = "dev"
    admin_bot_token: SecretStr
    admin_telegram_user_ids: frozenset[int]

    model_config = SettingsConfigDict(
        env_file=(".env", "../../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @field_validator("admin_telegram_user_ids")
    @classmethod
    def validate_admin_telegram_user_ids(
        cls,
        value: frozenset[int],
    ) -> frozenset[int]:
        if not value:
            raise ValueError("At least one admin Telegram user ID is required")

        if any(user_id <= 0 for user_id in value):
            raise ValueError("Admin Telegram user IDs must be positive")

        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
