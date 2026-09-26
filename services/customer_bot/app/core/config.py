from functools import lru_cache
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: Literal["dev", "test", "prod"] = "dev"
    customer_bot_token: SecretStr
    customer_bot_internal_api_secret: SecretStr
    api_gateway_base_url: str = "http://127.0.0.1:8000"
    customer_miniapp_url: str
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

    @field_validator("customer_bot_internal_api_secret")
    @classmethod
    def validate_customer_bot_internal_api_secret(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value()) < 32:
            raise ValueError(
                "Customer Bot internal API secret must be at least 32 characters"
            )

        return value

    @model_validator(mode="after")
    def validate_runtime_configuration(self) -> "Settings":
        parsed_url = urlsplit(self.customer_miniapp_url)
        if (
            parsed_url.scheme != "https"
            or not parsed_url.netloc
            or parsed_url.username is not None
            or parsed_url.password is not None
        ):
            raise ValueError("CUSTOMER_MINIAPP_URL must be a valid HTTPS URL")

        if self.app_env == "prod" and self.redis_url is None:
            raise ValueError("REDIS_URL is required in production webhook mode")

        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
