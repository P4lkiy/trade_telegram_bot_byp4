from functools import lru_cache

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: str = "dev"
    admin_bot_token: SecretStr
    admin_telegram_user_ids: frozenset[int]
    admin_bot_internal_api_secret: SecretStr
    admin_bot_request_signing_secret: SecretStr | None = None
    api_gateway_base_url: str = "http://127.0.0.1:8000"
    media_service_base_url: str = "http://127.0.0.1:8001"
    media_service_internal_api_secret: SecretStr
    media_max_image_bytes: int = Field(
        default=8 * 1024 * 1024,
        ge=1,
        le=20 * 1024 * 1024,
    )
    media_max_images_per_variant: int = Field(default=8, ge=1, le=20)
    redis_url: SecretStr | None = None
    telegram_fsm_state_ttl_seconds: int = Field(
        default=604800,
        ge=3600,
        le=2592000,
    )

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

    @field_validator("admin_bot_request_signing_secret")
    @classmethod
    def validate_admin_bot_request_signing_secret(
        cls,
        value: SecretStr | None,
    ) -> SecretStr | None:
        if value is not None and len(value.get_secret_value()) < 32:
            raise ValueError(
                "Admin Bot request signing secret must be at least 32 characters"
            )
        return value

    @field_validator("media_service_internal_api_secret")
    @classmethod
    def validate_media_service_internal_api_secret(
        cls,
        value: SecretStr,
    ) -> SecretStr:
        if len(value.get_secret_value()) < 32:
            raise ValueError(
                "Media Service internal API secret must be at least 32 characters"
            )

        return value

    @model_validator(mode="after")
    def validate_runtime_configuration(self) -> "Settings":
        if self.app_env == "prod" and self.redis_url is None:
            raise ValueError("REDIS_URL is required in production webhook mode")

        if self.app_env == "prod" and self.admin_bot_request_signing_secret is None:
            raise ValueError(
                "Admin Bot request signing secret is required in production"
            )

        if (
            self.admin_bot_request_signing_secret is not None
            and self.admin_bot_request_signing_secret.get_secret_value()
            == self.admin_bot_internal_api_secret.get_secret_value()
        ):
            raise ValueError("Admin Bot signing and internal API secrets must differ")

        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
