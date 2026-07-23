from app.cli.telegram_webhook import (
    build_payload_for_bot,
    mask_payload,
    mask_secret,
    mask_webhook_url,
)
from app.core.config import settings


def test_mask_secret_keeps_only_prefix() -> None:
    assert mask_secret("1234567890") == "123456..."


def test_mask_payload_masks_secrets() -> None:
    payload = {
        "url": "https://api.example.com/webhooks/telegram/customer/path-secret",
        "secret_token": "1234567890",
    }

    assert mask_payload(payload) == {
        "url": "https://api.example.com/webhooks/telegram/customer/***",
        "secret_token": "123456...",
    }


def test_build_payload_for_customer_bot() -> None:
    payload = build_payload_for_bot("customer")

    assert payload["url"].endswith(
        f"/webhooks/telegram/customer/{settings.customer_webhook_path_secret}"
    )
    assert payload["secret_token"] == settings.customer_webhook_secret


def test_mask_webhook_url_hides_path_secret() -> None:
    result = mask_webhook_url(
        "https://api.example.com/webhooks/telegram/customer/path-secret"
    )

    assert result == "https://api.example.com/webhooks/telegram/customer/***"
