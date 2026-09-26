from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from app.api.webhooks import get_telegram_update_publisher
from app.core.config import settings
from app.main import app


CUSTOMER_WEBHOOK_URL = (
    f"/webhooks/telegram/customer/{settings.customer_webhook_path_secret}"
)


@pytest.fixture
def client() -> TestClient:
    publisher = AsyncMock()
    publisher.publish.return_value = True
    app.dependency_overrides[get_telegram_update_publisher] = lambda: publisher

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()


ADMIN_WEBHOOK_URL = f"/webhooks/telegram/admin/{settings.admin_webhook_path_secret}"


def test_customer_webhook_rejects_missing_secret(client: TestClient) -> None:
    response = client.post(CUSTOMER_WEBHOOK_URL, json={"update_id": 1})

    assert response.status_code == 403


def test_customer_webhook_rejects_wrong_secret(client: TestClient) -> None:
    response = client.post(
        CUSTOMER_WEBHOOK_URL,
        headers={"X-Telegram-Bot-Api-Secret-Token": "wrong"},
        json={"update_id": 1},
    )

    assert response.status_code == 403


def test_customer_webhook_queues_valid_update(client: TestClient) -> None:
    response = client.post(
        CUSTOMER_WEBHOOK_URL,
        headers={"X-Telegram-Bot-Api-Secret-Token": settings.customer_webhook_secret},
        json={"update_id": 1},
    )

    assert response.status_code == 200
    assert response.json() == {"ok": True, "duplicate": False}


def test_customer_webhook_returns_503_without_a_publisher() -> None:
    with TestClient(app) as client:
        response = client.post(
            CUSTOMER_WEBHOOK_URL,
            headers={
                "X-Telegram-Bot-Api-Secret-Token": settings.customer_webhook_secret
            },
            json={"update_id": 1},
        )

    assert response.status_code == 503
    assert response.json() == {
        "detail": "Webhook processing is temporarily unavailable"
    }


def test_admin_webhook_queues_valid_update(client: TestClient) -> None:
    response = client.post(
        ADMIN_WEBHOOK_URL,
        headers={"X-Telegram-Bot-Api-Secret-Token": settings.admin_webhook_secret},
        json={"update_id": 1},
    )

    assert response.status_code == 200
    assert response.json() == {"ok": True, "duplicate": False}


def test_customer_webhook_rejects_wrong_path_secret(client: TestClient) -> None:
    response = client.post(
        "/webhooks/telegram/customer/wrong",
        headers={"X-Telegram-Bot-Api-Secret-Token": settings.customer_webhook_secret},
        json={"update_id": 1},
    )

    assert response.status_code == 403


def test_customer_webhook_rejects_non_ascii_path_secret(client: TestClient) -> None:
    response = client.post(
        "/webhooks/telegram/customer/%D1%82%D0%B5%D1%81%D1%82",
        headers={"X-Telegram-Bot-Api-Secret-Token": settings.customer_webhook_secret},
        json={"update_id": 1},
    )

    assert response.status_code == 403


def test_admin_webhook_rejects_wrong_path_secret(client: TestClient) -> None:
    response = client.post(
        "/webhooks/telegram/admin/wrong",
        headers={"X-Telegram-Bot-Api-Secret-Token": settings.admin_webhook_secret},
        json={"update_id": 1},
    )

    assert response.status_code == 403
