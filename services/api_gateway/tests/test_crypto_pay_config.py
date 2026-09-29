import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_settings_parses_crypto_pay_assets_from_csv_environment_value(
    tmp_path,
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "CUSTOMER_BOT_TOKEN=test-customer-token\n"
        "ADMIN_BOT_TOKEN=test-admin-token\n"
        "ADMIN_TELEGRAM_USER_IDS=[123456789]\n"
        "ADMIN_BOT_INTERNAL_API_SECRET=admin-internal-secret-123456789012\n"
        "CUSTOMER_BOT_INTERNAL_API_SECRET=customer-internal-secret-123456789012\n"
        "CUSTOMER_WEBHOOK_SECRET=customer_webhook_secret_1234567890\n"
        "ADMIN_WEBHOOK_SECRET=admin_webhook_secret_1234567890123\n"
        "CUSTOMER_WEBHOOK_PATH_SECRET=customer_webhook_path_secret_123456\n"
        "ADMIN_WEBHOOK_PATH_SECRET=admin_webhook_path_secret_123456789\n"
        "MINIAPP_SESSION_SECRET=miniapp_session_secret_123456789012\n"
        "MOCK_PAYMENT_WEBHOOK_SECRET=mock-payment-webhook-secret-123456\n"
        "ACCESS_CODE_HMAC_SECRET=access_code_hmac_secret_123456789012\n"
        "DATABASE_URL=postgresql+asyncpg://user:password@127.0.0.1:5432/test\n"
        "PAYMENT_PROVIDER=crypto_pay\n"
        "CRYPTO_PAY_API_TOKEN=crypto-pay-api-token\n"
        "CRYPTO_PAY_ACCEPTED_ASSETS=USDT, TON\n"
        "CRYPTO_PAY_WEBHOOK_PATH_SECRET=crypto-pay-webhook-path-secret-123456\n",
        encoding="utf-8",
    )

    settings = Settings(_env_file=env_file)

    assert settings.payment_provider == "crypto_pay"
    assert settings.crypto_pay_accepted_assets == ("USDT", "TON")


def test_settings_rejects_untrusted_crypto_pay_api_url(tmp_path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "CUSTOMER_BOT_TOKEN=test-customer-token\n"
        "ADMIN_BOT_TOKEN=test-admin-token\n"
        "ADMIN_TELEGRAM_USER_IDS=[123456789]\n"
        "ADMIN_BOT_INTERNAL_API_SECRET=admin-internal-secret-123456789012\n"
        "CUSTOMER_BOT_INTERNAL_API_SECRET=customer-internal-secret-123456789012\n"
        "CUSTOMER_WEBHOOK_SECRET=customer_webhook_secret_1234567890\n"
        "ADMIN_WEBHOOK_SECRET=admin_webhook_secret_1234567890123\n"
        "CUSTOMER_WEBHOOK_PATH_SECRET=customer_webhook_path_secret_123456\n"
        "ADMIN_WEBHOOK_PATH_SECRET=admin_webhook_path_secret_123456789\n"
        "MINIAPP_SESSION_SECRET=miniapp_session_secret_123456789012\n"
        "MOCK_PAYMENT_WEBHOOK_SECRET=mock-payment-webhook-secret-123456\n"
        "ACCESS_CODE_HMAC_SECRET=access_code_hmac_secret_123456789012\n"
        "DATABASE_URL=postgresql+asyncpg://user:password@127.0.0.1:5432/test\n"
        "CRYPTO_PAY_BASE_URL=https://crypto-pay.example.test/api\n",
        encoding="utf-8",
    )

    with pytest.raises(ValidationError, match="Crypto Pay API URL is not supported"):
        Settings(_env_file=env_file)


def test_settings_requires_rate_limiting_in_production(tmp_path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "APP_ENV=prod\n"
        "PUBLIC_API_BASE_URL=https://api.example.com\n"
        "ALLOWED_HOSTS=api.example.com\n"
        "MINIAPP_ALLOWED_ORIGIN=https://miniapp.example.com\n"
        "CUSTOMER_BOT_TOKEN=test-customer-token\n"
        "ADMIN_BOT_TOKEN=test-admin-token\n"
        "ADMIN_TELEGRAM_USER_IDS=[123456789]\n"
        "ADMIN_BOT_INTERNAL_API_SECRET=admin-internal-secret-123456789012\n"
        "CUSTOMER_BOT_INTERNAL_API_SECRET=customer-internal-secret-123456789012\n"
        "CUSTOMER_WEBHOOK_SECRET=customer_webhook_secret_1234567890\n"
        "ADMIN_WEBHOOK_SECRET=admin_webhook_secret_1234567890123\n"
        "CUSTOMER_WEBHOOK_PATH_SECRET=customer_webhook_path_secret_123456\n"
        "ADMIN_WEBHOOK_PATH_SECRET=admin_webhook_path_secret_123456789\n"
        "MINIAPP_SESSION_SECRET=miniapp_session_secret_123456789012\n"
        "MOCK_PAYMENT_WEBHOOK_SECRET=mock-payment-webhook-secret-123456\n"
        "ACCESS_CODE_HMAC_SECRET=access_code_hmac_secret_123456789012\n"
        "DATABASE_URL=postgresql+asyncpg://user:password@127.0.0.1:5432/test\n",
        encoding="utf-8",
    )

    with pytest.raises(ValidationError, match="Rate limiting must be enabled"):
        Settings(_env_file=env_file)


def test_settings_accepts_redis_rate_limiting_in_production(tmp_path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "APP_ENV=prod\n"
        "PUBLIC_API_BASE_URL=https://api.example.com\n"
        "ALLOWED_HOSTS=api.example.com\n"
        "MINIAPP_ALLOWED_ORIGIN=https://miniapp.example.com\n"
        "RATE_LIMIT_ENABLED=true\n"
        "REDIS_URL=redis://127.0.0.1:6380/0\n"
        "ADMIN_BOT_REQUEST_SIGNING_SECRET=admin-signing-secret-1234567890123456\n"
        "CASH_ONLY_ENABLED=true\n"
        "CUSTOMER_BOT_TOKEN=test-customer-token\n"
        "ADMIN_BOT_TOKEN=test-admin-token\n"
        "ADMIN_TELEGRAM_USER_IDS=[123456789]\n"
        "ADMIN_BOT_INTERNAL_API_SECRET=admin-internal-secret-123456789012\n"
        "CUSTOMER_BOT_INTERNAL_API_SECRET=customer-internal-secret-123456789012\n"
        "CUSTOMER_WEBHOOK_SECRET=customer_webhook_secret_1234567890\n"
        "ADMIN_WEBHOOK_SECRET=admin_webhook_secret_1234567890123\n"
        "CUSTOMER_WEBHOOK_PATH_SECRET=customer_webhook_path_secret_123456\n"
        "ADMIN_WEBHOOK_PATH_SECRET=admin_webhook_path_secret_123456789\n"
        "MINIAPP_SESSION_SECRET=miniapp_session_secret_123456789012\n"
        "MOCK_PAYMENT_WEBHOOK_SECRET=mock-payment-webhook-secret-123456\n"
        "ACCESS_CODE_HMAC_SECRET=access_code_hmac_secret_123456789012\n"
        "DATABASE_URL=postgresql+asyncpg://user:password@127.0.0.1:5432/test\n",
        encoding="utf-8",
    )

    settings = Settings(_env_file=env_file)

    assert settings.miniapp_allowed_origins == ("https://miniapp.example.com",)
    assert settings.allowed_hosts == ("api.example.com",)


def test_settings_rejects_reused_admin_signing_secret() -> None:
    with pytest.raises(ValidationError, match="must differ"):
        Settings(
            _env_file=None,
            customer_bot_token="test-customer-token",
            admin_bot_token="test-admin-token",
            admin_telegram_user_ids={123},
            admin_bot_internal_api_secret="same-secret-12345678901234567890",
            admin_bot_request_signing_secret="same-secret-12345678901234567890",
            customer_webhook_secret="c" * 32,
            admin_webhook_secret="a" * 32,
            customer_webhook_path_secret="p" * 32,
            admin_webhook_path_secret="q" * 32,
            miniapp_session_secret="m" * 32,
            mock_payment_webhook_secret="w" * 32,
            access_code_hmac_secret="h" * 32,
            database_url="postgresql+asyncpg://user:password@127.0.0.1/test",
            redis_url="redis://127.0.0.1:6380/0",
        )
