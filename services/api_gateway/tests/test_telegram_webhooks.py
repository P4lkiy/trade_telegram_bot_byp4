from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app

from app.services.telegram_webhook_config import (
    build_admin_set_webhook_payload,
    build_customer_set_webhook_payload,
    build_webhook_url,
)


client = TestClient(app)

CUSTOMER_WEBHOOK_URL = (
    f"/webhooks/telegram/customer/{settings.customer_webhook_path_secret}"
)
ADMIN_WEBHOOK_URL = f"/webhooks/telegram/admin/{settings.admin_webhook_path_secret}"


def test_customer_webhook_rejects_missing_secret() -> None:
    response = client.post(CUSTOMER_WEBHOOK_URL, json={"update_id": 1})

    assert response.status_code == 403


def test_customer_webhook_rejects_wrong_secret() -> None:
    response = client.post(
        CUSTOMER_WEBHOOK_URL,
        headers={"X-Telegram-Bot-Api-Secret-Token": "wrong"},
        json={"update_id": 1},
    )

    assert response.status_code == 403


def test_customer_webhook_accepts_valid_secret() -> None:
    response = client.post(
        CUSTOMER_WEBHOOK_URL,
        headers={"X-Telegram-Bot-Api-Secret-Token": settings.customer_webhook_secret},
        json={"update_id": 1},
    )

    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_admin_webhook_accepts_valid_secret() -> None:
    response = client.post(
        ADMIN_WEBHOOK_URL,
        headers={"X-Telegram-Bot-Api-Secret-Token": settings.admin_webhook_secret},
        json={"update_id": 1},
    )

    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_customer_webhook_rejects_wrong_path_secret() -> None:
    response = client.post(
        "/webhooks/telegram/customer/wrong",
        headers={"X-Telegram-Bot-Api-Secret-Token": settings.customer_webhook_secret},
        json={"update_id": 1},
    )

    assert response.status_code == 403


def test_admin_webhook_rejects_wrong_path_secret() -> None:
    response = client.post(
        "/webhooks/telegram/admin/wrong",
        headers={"X-Telegram-Bot-Api-Secret-Token": settings.admin_webhook_secret},
        json={"update_id": 1},
    )

    assert response.status_code == 403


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
    assert payload["drop_pending_updates"] is False


def test_build_admin_set_webhook_payload() -> None:
    payload = build_admin_set_webhook_payload()

    assert payload["url"] == (
        f"{settings.public_api_base_url.rstrip('/')}"
        f"/webhooks/telegram/admin/{settings.admin_webhook_path_secret}"
    )
    assert payload["secret_token"] == settings.admin_webhook_secret
    assert payload["allowed_updates"] == ["message", "callback_query"]
    assert payload["drop_pending_updates"] is False
