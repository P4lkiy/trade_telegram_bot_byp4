from typing import Annotated
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from app.security.delivery_pii import (
    DeliveryPiiEncryptionKeyError,
    build_delivery_pii_fernet,
)


CRYPTO_PAY_API_BASE_URLS = frozenset(
    {
        "https://pay.crypt.bot/api",
        "https://testnet-pay.crypt.bot/api",
    },
)


class Settings(BaseSettings):
    app_env: str = "dev"
    app_name: str = "markjanebot-api"
    public_api_base_url: str = "https://api.example.com"

    customer_bot_token: str
    admin_bot_token: str
    admin_telegram_user_ids: frozenset[int]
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
    cash_order_reservation_ttl_seconds: int = Field(
        default=3600,
        gt=0,
    )
    payment_provider: str = "mock"
    mock_payment_webhook_secret: SecretStr
    crypto_pay_api_token: SecretStr | None = None
    crypto_pay_base_url: str = "https://testnet-pay.crypt.bot/api"
    crypto_pay_accepted_assets: Annotated[tuple[str, ...], NoDecode] = (
        "USDT",
        "TON",
    )
    crypto_pay_request_timeout_seconds: float = Field(default=10, gt=0, le=60)
    crypto_pay_webhook_path_secret: SecretStr | None = None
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

    @field_validator("crypto_pay_base_url")
    @classmethod
    def validate_crypto_pay_base_url(cls, value: str) -> str:
        normalized_value = value.rstrip("/")
        parsed_url = urlsplit(normalized_value)
        if (
            parsed_url.scheme != "https"
            or parsed_url.query
            or parsed_url.fragment
            or normalized_value not in CRYPTO_PAY_API_BASE_URLS
        ):
            raise ValueError("Crypto Pay API URL is not supported")

        return normalized_value

    @field_validator("crypto_pay_accepted_assets", mode="before")
    @classmethod
    def parse_crypto_pay_accepted_assets(
        cls,
        value: object,
    ) -> tuple[str, ...]:
        if isinstance(value, str):
            raw_assets = value.split(",")
        elif isinstance(value, (list, tuple)):
            raw_assets = value
        else:
            raise ValueError("Crypto Pay accepted assets must be a list or CSV string")

        assets = tuple(
            asset.strip().upper()
            for asset in raw_assets
            if isinstance(asset, str) and asset.strip()
        )
        if not assets:
            raise ValueError("At least one Crypto Pay asset is required")

        unsupported_assets = set(assets).difference(
            {"USDT", "TON", "BTC", "ETH", "LTC", "BNB", "TRX", "USDC", "JET"},
        )
        if unsupported_assets:
            raise ValueError("Crypto Pay accepted assets contain unsupported values")

        return tuple(dict.fromkeys(assets))

    @field_validator("crypto_pay_webhook_path_secret")
    @classmethod
    def validate_crypto_pay_webhook_path_secret(
        cls,
        value: SecretStr | None,
    ) -> SecretStr | None:
        if value is not None and len(value.get_secret_value()) < 32:
            raise ValueError(
                "Crypto Pay webhook path secret must be at least 32 characters"
            )

        return value

    @model_validator(mode="after")
    def validate_crypto_pay_configuration(self) -> "Settings":
        if self.payment_provider != "crypto_pay":
            return self

        if self.crypto_pay_api_token is None:
            raise ValueError("Crypto Pay API token is required")

        if self.crypto_pay_webhook_path_secret is None:
            raise ValueError("Crypto Pay webhook path secret is required")

        return self

    model_config = SettingsConfigDict(
        env_file=(".env", "../../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
