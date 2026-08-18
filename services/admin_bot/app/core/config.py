from functools import lru_cache

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: str = "dev"
    admin_bot_token: SecretStr
    admin_telegram_user_ids: frozenset[int]
    admin_bot_internal_api_secret: SecretStr
    api_gateway_base_url: str = "http://127.0.0.1:8000"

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

    @field_validator("admin_bot_internal_api_secret")
    @classmethod
    def validate_admin_bot_internal_api_secret(
        cls,
        value: SecretStr,
    ) -> SecretStr:
        if len(value.get_secret_value()) < 32:
            raise ValueError(
                "Admin Bot internal API secret must be at least 32 characters"
            )

        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
