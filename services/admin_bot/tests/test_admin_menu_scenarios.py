import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID

import httpx
import pytest

from app.clients.api_gateway import (
    INTERNAL_SECRET_HEADER,
    AccessCodeRecord,
    AdminActor,
    ApiGatewayClient,
)
from app.routers.admin import (
    MENU_SCREENS,
    create_admin_router,
    parse_custom_analytics_dates,
)
from app.routers.admin_codes import format_code_record


@pytest.mark.parametrize(
    ("callback_data", "expected_handler"),
    [
        ("admin:codes-history", "open_history"),
        ("admin:codes-page:10", "open_history_page"),
        ("admin:codes-search", "request_code_query"),
        ("admin:codes-search-cancel", "cancel_code_search"),
        ("admin:settings-profile", "open_admin_settings"),
        ("admin:settings-notifications", "open_admin_settings"),
        ("admin:settings:notify:0", "toggle_admin_notifications"),
        ("admin:analytics-custom", "request_analytics_start"),
    ],
)
def test_menu_buttons_reach_real_handlers(callback_data, expected_handler) -> None:
    async def scenario() -> None:
        router = create_admin_router(
            allowed_user_ids=frozenset({123}),
            api_gateway_client=AsyncMock(),
            media_service_client=AsyncMock(),
            media_max_images_per_variant=8,
            media_max_image_bytes=8 * 1024 * 1024,
        )
        for handler in router.callback_query.handlers:
            matched, _ = await handler.check(SimpleNamespace(data=callback_data))
            if matched:
                assert handler.callback.__name__ == expected_handler
                break
        else:
            pytest.fail(f"No handler for {callback_data}")

    asyncio.run(scenario())


def test_every_section_action_has_a_specific_handler() -> None:
    async def scenario() -> None:
        router = create_admin_router(
            allowed_user_ids=frozenset({123}),
            api_gateway_client=AsyncMock(),
            media_service_client=AsyncMock(),
            media_max_images_per_variant=8,
            media_max_image_bytes=8 * 1024 * 1024,
        )
        for section, (_, buttons, _) in MENU_SCREENS.items():
            for _, action in buttons:
                event = SimpleNamespace(data=f"admin:{action}")
                for handler in router.callback_query.handlers:
                    matched, _ = await handler.check(event)
                    if matched:
                        assert handler.callback.__name__ != "open_admin_section", (
                            section,
                            action,
                        )
                        break
                else:
                    pytest.fail(f"No handler for {section}/{action}")

    asyncio.run(scenario())


def test_custom_analytics_uses_berlin_calendar_days_across_dst() -> None:
    period = parse_custom_analytics_dates(
        "2026-03-28",
        "2026-03-29",
        now=datetime(2026, 4, 1, tzinfo=UTC),
    )
    assert period == (
        datetime(2026, 3, 27, 23, tzinfo=UTC),
        datetime(2026, 3, 29, 22, tzinfo=UTC),
    )
    assert parse_custom_analytics_dates("2026-03-30", "2026-03-29") is None
    assert parse_custom_analytics_dates("2025-01-01", "2026-04-01") is None


def test_code_record_never_shows_raw_code_or_digest() -> None:
    record = AccessCodeRecord(
        id=UUID("00000000-0000-0000-0000-000000000044"),
        status="redeemed",
        created_at=datetime(2030, 1, 1, tzinfo=UTC),
        expires_at=datetime(2030, 1, 8, tzinfo=UTC),
        redeemed_at=datetime(2030, 1, 2, tzinfo=UTC),
        revoked_at=None,
        redeemed_by_telegram_user_id=123,
    )
    text = format_code_record(record)
    assert "00000000-0000-0000-0000-000000000044" in text
    assert "Telegram ID клиента: 123" in text
    assert "Исходный код не хранится" in text


def test_access_code_lookup_sends_query_in_body_and_profile_toggle() -> None:
    async def scenario() -> None:
        requests = []

        async def handler(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            if request.url.path.endswith("/lookup"):
                return httpx.Response(
                    200,
                    json={
                        "id": "00000000-0000-0000-0000-000000000044",
                        "status": "active",
                        "created_at": "2030-01-01T00:00:00Z",
                        "expires_at": "2030-01-08T00:00:00Z",
                        "redeemed_at": None,
                        "revoked_at": None,
                        "redeemed_by_telegram_user_id": None,
                    },
                )
            return httpx.Response(
                200,
                json={
                    "telegram_user_id": 123,
                    "telegram_username": "mark_admin",
                    "first_name": "Mark",
                    "last_name": None,
                    "admin_order_notifications_enabled": False,
                },
            )

        async with httpx.AsyncClient(
            base_url="http://api.local:8000", transport=httpx.MockTransport(handler)
        ) as http_client:
            client = ApiGatewayClient(http_client, "test-internal-secret")
            code = await client.find_access_code("ABCD-EFGH-JKLM-NPQR-STUV")
            profile = await client.set_admin_notifications(
                AdminActor(123, "mark_admin", "Mark", None, "ru"), enabled=False
            )

        assert code is not None
        assert code.status == "active"
        assert profile.admin_order_notifications_enabled is False
        assert "ABCD" not in str(requests[0].url)
        assert b"ABCD-EFGH-JKLM-NPQR-STUV" in requests[0].content
        assert requests[0].headers[INTERNAL_SECRET_HEADER] == "test-internal-secret"
        assert requests[1].method == "PATCH"

    asyncio.run(scenario())
