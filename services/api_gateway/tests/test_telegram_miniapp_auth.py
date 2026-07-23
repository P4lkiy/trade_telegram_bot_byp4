import json
import time
from urllib.parse import urlencode

from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.security.telegram_init_data import (
    build_data_check_string,
    calculate_init_data_hash,
)


client = TestClient(app)


def build_valid_init_data() -> str:
    data = {
        "auth_date": str(int(time.time())),
        "query_id": "query-1",
        "user": json.dumps(
            {
                "id": 123,
                "first_name": "Mark",
                "username": "mark",
            },
            separators=(",", ":"),
        ),
    }
    data["hash"] = calculate_init_data_hash(
        data_check_string=build_data_check_string(data),
        bot_token=settings.customer_bot_token,
    )

    return urlencode(data)


def test_authenticate_telegram_miniapp_accepts_valid_init_data() -> None:
    response = client.post(
        "/auth/telegram-miniapp",
        json={"init_data": build_valid_init_data()},
    )

    assert response.status_code == 200
    assert response.json() == {
        "telegram_user_id": 123,
        "first_name": "Mark",
        "username": "mark",
    }


def test_authenticate_telegram_miniapp_rejects_tampered_init_data() -> None:
    tampered_init_data = build_valid_init_data().replace(
        "query_id=query-1",
        "query_id=query-2",
    )

    response = client.post(
        "/auth/telegram-miniapp",
        json={"init_data": tampered_init_data},
    )

    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid Telegram Mini App data"}


def test_authenticate_telegram_miniapp_requires_init_data() -> None:
    response = client.post("/auth/telegram-miniapp", json={})

    assert response.status_code == 422
