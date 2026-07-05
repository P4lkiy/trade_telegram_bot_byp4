from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app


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
