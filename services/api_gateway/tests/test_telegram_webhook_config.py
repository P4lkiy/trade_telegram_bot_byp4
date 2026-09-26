from app.core.config import settings
from app.services.telegram_webhook_config import (
    build_admin_set_webhook_payload,
    build_customer_set_webhook_payload,
    build_webhook_url,
)


def test_build_webhook_url_strips_trailing_slash() -> None:
    webhook_url = build_webhook_url(
        base_url="https://api.example.com/",
        bot_kind="customer",
        path_secret="secret",
    )

    assert webhook_url == "https://api.example.com/webhooks/telegram/customer/secret"


def test_build_customer_set_webhook_payload() -> None:
    payload = build_customer_set_webhook_payload()

    assert payload["url"] == (
        f"{settings.public_api_base_url.rstrip('/')}"
        f"/webhooks/telegram/customer/{settings.customer_webhook_path_secret}"
    )
    assert payload["secret_token"] == settings.customer_webhook_secret
    assert payload["allowed_updates"] == ["message", "callback_query"]
    assert payload["max_connections"] == settings.telegram_webhook_max_connections
    assert payload["drop_pending_updates"] is False


def test_build_admin_set_webhook_payload() -> None:
    payload = build_admin_set_webhook_payload()

    assert payload["url"] == (
        f"{settings.public_api_base_url.rstrip('/')}"
        f"/webhooks/telegram/admin/{settings.admin_webhook_path_secret}"
    )
    assert payload["secret_token"] == settings.admin_webhook_secret
    assert payload["allowed_updates"] == ["message", "callback_query"]
    assert payload["max_connections"] == settings.telegram_webhook_max_connections
    assert payload["drop_pending_updates"] is False
