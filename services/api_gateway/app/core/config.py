import re
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, ValidationInfo, field_validator, model_validator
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
MINIMUM_SECRET_LENGTH = 32
TELEGRAM_WEBHOOK_SECRET_PATTERN = re.compile(r"^[A-Za-z0-9_-]{32,256}$")
WEBHOOK_PATH_SECRET_PATTERN = re.compile(r"^[A-Za-z0-9_-]{32,256}$")


class Settings(BaseSettings):
    app_env: Literal["dev", "test", "prod"] = "dev"
    app_name: str = "markjanebot-api"
    public_api_base_url: str = "https://api.example.com"

    customer_bot_token: str
    admin_bot_token: str
    admin_telegram_user_ids: frozenset[int]
    admin_bot_internal_api_secret: SecretStr
    admin_bot_request_signing_secret: SecretStr | None = None
    customer_bot_internal_api_secret: SecretStr | None = None

    customer_webhook_secret: str
    admin_webhook_secret: str

    customer_webhook_path_secret: str
    admin_webhook_path_secret: str

    miniapp_allowed_origin: str = "http://localhost:5173"
    miniapp_allowed_additional_origins: Annotated[tuple[str, ...], NoDecode] = ()
    allowed_hosts: Annotated[tuple[str, ...], NoDecode] = (
        "localhost",
        "127.0.0.1",
        "testserver",
    )
    max_request_body_bytes: int = Field(default=262_144, ge=1_024, le=10_485_760)
    miniapp_session_secret: str
    miniapp_session_ttl_seconds: int = 900
    age_verification_enabled: bool = True

    order_reservation_ttl_seconds: int = Field(
        default=900,
        gt=0,
    )
    cash_order_reservation_ttl_seconds: int = Field(
        default=3600,
        gt=0,
    )
    cash_only_enabled: bool = False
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

    redis_url: str | None = None
    telegram_update_deduplication_ttl_seconds: int = Field(
        default=172800,
        ge=86400,
        le=604800,
    )
    telegram_webhook_max_connections: int = Field(default=10, ge=1, le=100)
    rate_limit_enabled: bool = False
    rate_limit_auth_requests: int = Field(default=10, gt=0)
    rate_limit_auth_window_seconds: int = Field(default=60, gt=0)
    rate_limit_access_code_redeem_requests: int = Field(default=5, gt=0)
    rate_limit_access_code_redeem_window_seconds: int = Field(default=60, gt=0)
    rate_limit_checkout_requests: int = Field(default=10, gt=0)
    rate_limit_checkout_window_seconds: int = Field(default=60, gt=0)
    rate_limit_payment_requests: int = Field(default=10, gt=0)
    rate_limit_payment_window_seconds: int = Field(default=60, gt=0)

    access_code_hmac_secret: str

    database_url: str

    @property
    def miniapp_allowed_origins(self) -> tuple[str, ...]:
        return tuple(
            dict.fromkeys(
                (
                    self.miniapp_allowed_origin,
                    *self.miniapp_allowed_additional_origins,
                )
            )
        )

    @field_validator(
        "miniapp_allowed_additional_origins", "allowed_hosts", mode="before"
    )
    @classmethod
    def parse_csv_values(
        cls,
        value: object,
        info: ValidationInfo,
    ) -> tuple[str, ...]:
        if isinstance(value, str):
            values = value.split(",")
        elif isinstance(value, (list, tuple)):
            values = value
        else:
            raise ValueError("Value must be a list or CSV string")

        normalized_values = tuple(
            item.strip() for item in values if isinstance(item, str) and item.strip()
        )
        if not normalized_values and info.field_name == "allowed_hosts":
            raise ValueError("At least one value is required")

        return tuple(dict.fromkeys(normalized_values))

    @field_validator("miniapp_allowed_origin", "miniapp_allowed_additional_origins")
    @classmethod
    def validate_miniapp_origins(
        cls,
        value: str | tuple[str, ...],
    ) -> str | tuple[str, ...]:
        origins = (value,) if isinstance(value, str) else value
        normalized_origins: list[str] = []

        for origin in origins:
            parsed_origin = urlsplit(origin)
            if (
                parsed_origin.scheme not in {"http", "https"}
                or not parsed_origin.netloc
                or parsed_origin.path not in {"", "/"}
                or parsed_origin.query
                or parsed_origin.fragment
                or parsed_origin.username is not None
                or parsed_origin.password is not None
            ):
                raise ValueError("Mini App origin must be a valid HTTP(S) origin")

            normalized_origins.append(
                f"{parsed_origin.scheme}://{parsed_origin.netloc}"
            )

        if isinstance(value, str):
            return normalized_origins[0]

        return tuple(normalized_origins)

    @field_validator("allowed_hosts")
    @classmethod
    def validate_allowed_hosts(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        for host in value:
            if (
                host == "*"
                or ":" in host
                or "/" in host
                or " " in host
                or host.startswith(".")
                or "*" in host
            ):
                raise ValueError("Allowed hosts must be hostnames without wildcards")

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
        if value is not None and len(value.get_secret_value()) < MINIMUM_SECRET_LENGTH:
            raise ValueError(
                "Admin Bot request signing secret must be at least 32 characters"
            )
        return value

    @field_validator("customer_bot_internal_api_secret")
    @classmethod
    def validate_customer_bot_internal_api_secret(
        cls,
        value: SecretStr | None,
    ) -> SecretStr | None:
        if value is not None and len(value.get_secret_value()) < 32:
            raise ValueError(
                "Customer Bot internal API secret must be at least 32 characters"
            )

        return value

    @field_validator("miniapp_session_secret", "access_code_hmac_secret")
    @classmethod
    def validate_application_secret(cls, value: str) -> str:
        if len(value) < MINIMUM_SECRET_LENGTH:
            raise ValueError(
                "Application secrets must be at least 32 characters",
            )

        return value

    @field_validator("customer_webhook_secret", "admin_webhook_secret")
    @classmethod
    def validate_telegram_webhook_secret(cls, value: str) -> str:
        if not TELEGRAM_WEBHOOK_SECRET_PATTERN.fullmatch(value):
            raise ValueError(
                "Telegram webhook secrets must be 32-256 URL-safe characters",
            )

        return value

    @field_validator("customer_webhook_path_secret", "admin_webhook_path_secret")
    @classmethod
    def validate_webhook_path_secret(cls, value: str) -> str:
        if not WEBHOOK_PATH_SECRET_PATTERN.fullmatch(value):
            raise ValueError(
                "Webhook path secrets must be 32-256 URL-safe characters",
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
    def validate_configuration(self) -> "Settings":
        if self.app_env == "prod":
            if any(
                not origin.startswith("https://")
                for origin in self.miniapp_allowed_origins
            ):
                raise ValueError("Production Mini App origins must use HTTPS")

            public_api_url = urlsplit(self.public_api_base_url)
            if (
                public_api_url.scheme != "https"
                or public_api_url.hostname is None
                or public_api_url.path not in {"", "/"}
                or public_api_url.query
                or public_api_url.fragment
            ):
                raise ValueError("Production public API URL must be an HTTPS origin")

            if public_api_url.hostname not in self.allowed_hosts:
                raise ValueError(
                    "ALLOWED_HOSTS must include the host from PUBLIC_API_BASE_URL"
                )

            if not self.rate_limit_enabled:
                raise ValueError("Rate limiting must be enabled in production")

        if self.rate_limit_enabled and self.redis_url is None:
            raise ValueError("REDIS_URL is required when rate limiting is enabled")

        if self.app_env == "prod" and self.customer_bot_internal_api_secret is None:
            raise ValueError(
                "Customer Bot internal API secret is required in production"
            )

        if self.app_env == "prod" and self.redis_url is None:
            raise ValueError("REDIS_URL is required for Telegram webhook delivery")

        if self.app_env == "prod" and self.admin_bot_request_signing_secret is None:
            raise ValueError(
                "Admin Bot request signing secret is required in production"
            )

        if self.app_env == "prod" and not self.cash_only_enabled:
            raise ValueError("Cash-only mode must be enabled in production")

        if self.admin_bot_request_signing_secret is not None and self.redis_url is None:
            raise ValueError("REDIS_URL is required for Admin Bot request signing")

        if (
            self.admin_bot_request_signing_secret is not None
            and self.admin_bot_request_signing_secret.get_secret_value()
            == self.admin_bot_internal_api_secret.get_secret_value()
        ):
            raise ValueError("Admin Bot signing and internal API secrets must differ")

        if self.cash_only_enabled or self.payment_provider != "crypto_pay":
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
