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
        "CUSTOMER_WEBHOOK_SECRET=customer-webhook-secret\n"
        "ADMIN_WEBHOOK_SECRET=admin-webhook-secret\n"
        "CUSTOMER_WEBHOOK_PATH_SECRET=customer-webhook-path-secret\n"
        "ADMIN_WEBHOOK_PATH_SECRET=admin-webhook-path-secret\n"
        "MINIAPP_SESSION_SECRET=miniapp-session-secret\n"
        "MOCK_PAYMENT_WEBHOOK_SECRET=mock-payment-webhook-secret-123456\n"
        "ACCESS_CODE_HMAC_SECRET=access-code-hmac-secret\n"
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
        "CUSTOMER_WEBHOOK_SECRET=customer-webhook-secret\n"
        "ADMIN_WEBHOOK_SECRET=admin-webhook-secret\n"
        "CUSTOMER_WEBHOOK_PATH_SECRET=customer-webhook-path-secret\n"
        "ADMIN_WEBHOOK_PATH_SECRET=admin-webhook-path-secret\n"
        "MINIAPP_SESSION_SECRET=miniapp-session-secret\n"
        "MOCK_PAYMENT_WEBHOOK_SECRET=mock-payment-webhook-secret-123456\n"
        "ACCESS_CODE_HMAC_SECRET=access-code-hmac-secret\n"
        "DATABASE_URL=postgresql+asyncpg://user:password@127.0.0.1:5432/test\n"
        "CRYPTO_PAY_BASE_URL=https://crypto-pay.example.test/api\n",
        encoding="utf-8",
    )

    with pytest.raises(ValidationError, match="Crypto Pay API URL is not supported"):
        Settings(_env_file=env_file)
