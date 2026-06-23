from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app


client = TestClient(app)


def test_customer_webhook_rejects_missing_secret() -> None:
    response = client.post("/webhooks/telegram/customer", json={"update_id": 1})

    assert response.status_code == 403


def test_customer_webhook_rejects_wrong_secret() -> None:
    response = client.post(
        "/webhooks/telegram/customer",
        headers={"X-Telegram-Bot-Api-Secret-Token": "wrong"},
        json={"update_id": 1},
    )

    assert response.status_code == 403


def test_customer_webhook_accepts_valid_secret() -> None:
    response = client.post(
        "/webhooks/telegram/customer",
        headers={"X-Telegram-Bot-Api-Secret-Token": settings.customer_webhook_secret},
        json={"update_id": 1},
    )

    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_admin_webhook_accepts_valid_secret() -> None:
    response = client.post(
        "/webhooks/telegram/admin",
        headers={"X-Telegram-Bot-Api-Secret-Token": settings.admin_webhook_secret},
        json={"update_id": 1},
    )

    assert response.status_code == 200
    assert response.json() == {"ok": True}