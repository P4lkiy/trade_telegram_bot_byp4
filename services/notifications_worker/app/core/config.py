from functools import lru_cache
from socket import gethostname
from uuid import uuid4

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def build_worker_id() -> str:
    return f"{gethostname()}-{uuid4().hex}"


class Settings(BaseSettings):
    app_env: str = "dev"
    admin_bot_token: SecretStr
    customer_bot_token: SecretStr
    database_url: SecretStr
    notifications_database_url: SecretStr | None = None
    redis_url: SecretStr = SecretStr("redis://127.0.0.1:6380/0")
    notification_worker_id: str = Field(default_factory=build_worker_id, min_length=1)
    notification_outbox_batch_size: int = Field(default=50, ge=1, le=200)
    notification_retry_delay_seconds: int = Field(default=30, ge=1, le=3600)
    notification_max_retry_delay_seconds: int = Field(
        default=3600,
        ge=1,
        le=86400,
    )
    notification_max_attempts: int = Field(default=10, ge=1, le=100)
    notification_delivered_retention_days: int = Field(default=90, ge=1, le=3650)
    notification_dead_retention_days: int = Field(default=180, ge=1, le=3650)
    notification_processing_timeout_seconds: int = Field(
        default=300,
        ge=30,
        le=3600,
    )
    notification_telegram_timeout_seconds: int = Field(default=10, ge=1, le=60)

    model_config = SettingsConfigDict(
        env_file=(".env", "../../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().startswith("postgresql+asyncpg://"):
            raise ValueError("DATABASE_URL must use the postgresql+asyncpg scheme")

        return value

    @field_validator("notifications_database_url")
    @classmethod
    def validate_notifications_database_url(
        cls,
        value: SecretStr | None,
    ) -> SecretStr | None:
        if value is None:
            return None

        if not value.get_secret_value().startswith("postgresql://"):
            raise ValueError(
                "NOTIFICATIONS_DATABASE_URL must use the postgresql scheme",
            )

        return value

    @model_validator(mode="after")
    def require_dedicated_database_url_outside_development(self) -> "Settings":
        if self.app_env != "dev" and self.notifications_database_url is None:
            raise ValueError(
                "NOTIFICATIONS_DATABASE_URL is required outside development",
            )

        return self

    @property
    def asyncpg_database_url(self) -> str:
        if self.notifications_database_url is not None:
            return self.notifications_database_url.get_secret_value()

        return self.database_url.get_secret_value().replace(
            "postgresql+asyncpg://",
            "postgresql://",
            1,
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
