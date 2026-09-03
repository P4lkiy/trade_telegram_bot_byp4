from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.security.delivery_pii import (
    DeliveryPiiEncryptionKeyError,
    build_delivery_pii_fernet,
)


class Settings(BaseSettings):
    app_env: str = "dev"
    app_name: str = "markjanebot-api"
    public_api_base_url: str = "https://api.example.com"

    customer_bot_token: str
    admin_bot_token: str
    admin_bot_internal_api_secret: SecretStr

    customer_webhook_secret: str
    admin_webhook_secret: str

    customer_webhook_path_secret: str
    admin_webhook_path_secret: str

    miniapp_allowed_origin: str = "http://localhost:5173"
    miniapp_session_secret: str
    miniapp_session_ttl_seconds: int = 900

    order_reservation_ttl_seconds: int = Field(
        default=900,
        gt=0,
    )
    payment_provider: str = "mock"
    mock_payment_webhook_secret: SecretStr
    delivery_pii_encryption_key: SecretStr | None = None

    access_code_hmac_secret: str

    database_url: str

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

    @field_validator("delivery_pii_encryption_key")
    @classmethod
    def validate_delivery_pii_encryption_key(
        cls,
        value: SecretStr | None,
    ) -> SecretStr | None:
        if value is None:
            return None

        try:
            build_delivery_pii_fernet(value.get_secret_value())
        except DeliveryPiiEncryptionKeyError as error:
            raise ValueError("Delivery PII encryption key is invalid") from error

        return value

    @field_validator("mock_payment_webhook_secret")
    @classmethod
    def validate_mock_payment_webhook_secret(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value()) < 32:
            raise ValueError(
                "Mock payment webhook secret must be at least 32 characters"
            )

        return value

    model_config = SettingsConfigDict(
        env_file=(".env", "../../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
