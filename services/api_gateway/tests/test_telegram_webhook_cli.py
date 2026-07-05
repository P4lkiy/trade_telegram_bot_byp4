from app.cli.telegram_webhook import build_payload_for_bot, mask_payload, mask_secret
from app.core.config import settings


def test_mask_secret_keeps_only_prefix() -> None:
    assert mask_secret("1234567890") == "123456..."


def test_mask_payload_masks_secret_token() -> None:
    payload = {
        "url": "https://api.example.com/webhook",
        "secret_token": "1234567890",
    }

    assert mask_payload(payload) == {
        "url": "https://api.example.com/webhook",
        "secret_token": "123456...",
    }


def test_build_payload_for_customer_bot() -> None:
    payload = build_payload_for_bot("customer")

    assert payload["url"].endswith(
        f"/webhooks/telegram/customer/{settings.customer_webhook_path_secret}"
    )
    assert payload["secret_token"] == settings.customer_webhook_secret
