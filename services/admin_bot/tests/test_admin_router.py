import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from aiogram.enums import ParseMode

from app.clients.api_gateway import (
    AdminActor,
    AdminOrder,
    AdminOrderDetails,
    ApiGatewayAuthenticationError,
    ApiGatewayResponseError,
    ApiGatewayUnavailableError,
    IssuedAccessCode,
    PendingReviewOrder,
    PendingReviewOrderItem,
)
from app.routers.admin import (
    MAIN_MENU_TEXT,
    build_analytics_overview_keyboard,
    build_analytics_period,
    build_main_menu,
    build_order_cancel_confirmation_keyboard,
    build_order_details_keyboard,
    create_admin_router,
    format_order_details,
    get_menu_screen,
    handle_accept_order,
    handle_create_access_code,
    handle_list_pending_review_orders,
)


def test_main_menu_contains_all_admin_sections() -> None:
    callback_data = [
        button.callback_data
        for row in build_main_menu().inline_keyboard
        for button in row
    ]

    assert MAIN_MENU_TEXT.startswith("<b>Панель администратора</b>")
    assert callback_data == [
        "admin:orders",
        "admin:products",
        "admin:access-codes",
        "admin:delivery",
        "admin:analytics",
        "admin:settings",
    ]


def test_orders_menu_contains_status_lists_and_navigation() -> None:
    text, keyboard = get_menu_screen("orders")
    callback_data = [
        button.callback_data for row in keyboard.inline_keyboard for button in row
    ]

    assert text.startswith("<b>Заказы</b>")
    assert callback_data == [
        "admin:orders-new",
        "admin:orders-awaiting-payment",
        "admin:orders-paid",
        "admin:orders-processing",
        "admin:orders-ready",
        "admin:orders-completed",
        "admin:orders-cancelled",
        "admin:orders-search",
        "admin:main",
        "admin:main",
    ]


@pytest.mark.parametrize(
    ("callback_data", "expected_handler"),
    [
        ("admin:orders-paid", "open_order_bucket"),
        ("admin:orders-ready", "open_order_bucket"),
        ("admin:orders-page:paid:10", "open_order_page"),
        ("admin:orders-search", "request_order_number"),
        ("admin:orders-search-cancel", "cancel_order_search"),
    ],
)
def test_order_buttons_reach_real_handlers(callback_data, expected_handler) -> None:
    async def scenario() -> None:
        router = create_admin_router(
            allowed_user_ids=frozenset({123}),
            api_gateway_client=AsyncMock(),
            media_service_client=AsyncMock(),
            media_max_images_per_variant=8,
            media_max_image_bytes=8 * 1024 * 1024,
        )
        event = SimpleNamespace(data=callback_data)
        for handler in router.callback_query.handlers:
            matched, _ = await handler.check(event)
            if matched:
                assert handler.callback.__name__ == expected_handler
                break
        else:
            pytest.fail(f"No handler for {callback_data}")

    asyncio.run(scenario())


@pytest.mark.parametrize("period", ["today", "week", "month", "last-month"])
def test_analytics_buttons_reach_period_handler(period: str) -> None:
    async def scenario() -> None:
        router = create_admin_router(
            allowed_user_ids=frozenset({123}),
            api_gateway_client=AsyncMock(),
            media_service_client=AsyncMock(),
            media_max_images_per_variant=8,
            media_max_image_bytes=8 * 1024 * 1024,
        )
        _, keyboard = get_menu_screen("analytics")
        callbacks = {
            button.callback_data for row in keyboard.inline_keyboard for button in row
        }
        callback_data = f"admin:analytics-{period}"
        assert callback_data in callbacks
        refresh_button = build_analytics_overview_keyboard(period).inline_keyboard[0][0]
        assert refresh_button.callback_data == callback_data

        event = SimpleNamespace(data=callback_data)
        for handler in router.callback_query.handlers:
            matched, _ = await handler.check(event)
            if matched:
                assert handler.callback.__name__ == "open_analytics_period"
                break
        else:
            pytest.fail(f"No handler for {callback_data}")

    asyncio.run(scenario())


def test_analytics_month_uses_berlin_calendar_boundaries() -> None:
    now = datetime(2026, 9, 1, 0, 30, tzinfo=UTC)

    current = build_analytics_period("month", now=now)
    previous = build_analytics_period("last-month", now=now)

    assert current == (
        "Текущий месяц",
        datetime(2026, 8, 31, 22, tzinfo=UTC),
        now,
    )
    assert previous == (
        "Прошлый месяц",
        datetime(2026, 7, 31, 22, tzinfo=UTC),
        datetime(2026, 8, 31, 22, tzinfo=UTC),
    )


def test_format_order_details_includes_recipient_data_only_in_card() -> None:
    order_id = UUID("00000000-0000-0000-0000-000000000040")
    text = format_order_details(
        AdminOrderDetails(
            id=order_id,
            status="pending_review",
            payment_method="cash",
            payment_status=None,
            total_amount=262300,
            currency="EUR",
            created_at=datetime(2030, 1, 1, 12, 0, tzinfo=UTC),
            delivery_title="Courier delivery",
            delivery_status="pending",
            recipient_name="Anna Customer",
            recipient_phone="+49123456789",
            address="Main street 1",
            items=(
                PendingReviewOrderItem(
                    product_title="Pod device",
                    variant_title="Mango, 20 mg",
                    quantity=2,
                ),
            ),
        )
    )

    assert "#00000000" in text
    assert "Anna Customer" in text
    assert "+49123456789" in text
    assert "Main street 1" in text
    assert "2 623.00 EUR" in text
    assert "01.01.2030 12:00 UTC" in text


def test_order_details_keyboard_contains_actions_and_cancel_confirmation() -> None:
    order_id = UUID("00000000-0000-0000-0000-000000000040")
    callbacks = [
        button.callback_data
        for row in build_order_details_keyboard(order_id).inline_keyboard
        for button in row
    ]
    confirmation_callbacks = [
        button.callback_data
        for row in build_order_cancel_confirmation_keyboard(order_id).inline_keyboard
        for button in row
    ]

    assert f"admin:order-action:accept:{order_id}" in callbacks
    assert f"admin:order-action:cash:{order_id}" in callbacks
    assert f"admin:order-cancel:{order_id}" in callbacks
    assert confirmation_callbacks[0] == f"admin:order-cancel-confirm:{order_id}"


class FakeApiGatewayClient:
    def __init__(self) -> None:
        self.create_access_code = AsyncMock()
        self.get_pending_review_orders = AsyncMock()
        self.accept_order = AsyncMock()


def build_message() -> SimpleNamespace:
    return SimpleNamespace(
        from_user=SimpleNamespace(
            id=123,
            username="mark_admin",
            first_name="Mark",
            last_name=None,
            language_code="ru",
        ),
        answer=AsyncMock(),
    )


def test_handle_create_access_code_sends_issued_code() -> None:
    async def scenario() -> None:
        message = build_message()
        api_gateway_client = FakeApiGatewayClient()
        api_gateway_client.create_access_code.return_value = IssuedAccessCode(
            id=UUID("00000000-0000-0000-0000-000000000001"),
            access_code="ABCD-EFGH-JKLM-NPQR-STUV",
            expires_at=datetime(2030, 1, 8, tzinfo=UTC),
        )

        await handle_create_access_code(
            message=message,
            api_gateway_client=api_gateway_client,
        )

        api_gateway_client.create_access_code.assert_awaited_once_with(
            admin=AdminActor(
                telegram_user_id=123,
                telegram_username="mark_admin",
                first_name="Mark",
                last_name=None,
                language_code="ru",
            ),
        )
        message.answer.assert_awaited_once_with(
            "Код доступа:\n"
            "<code>ABCD-EFGH-JKLM-NPQR-STUV</code>\n"
            "Действует до: 2030-01-08 00:00 UTC",
            parse_mode=ParseMode.HTML,
        )

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("error", "expected_message"),
    [
        (
            ApiGatewayAuthenticationError("Invalid secret"),
            "Ошибка авторизации внутреннего API. Проверь настройку сервера.",
        ),
        (
            ApiGatewayUnavailableError("Unavailable"),
            "Сервис кодов временно недоступен. Повтори попытку позже.",
        ),
        (
            ApiGatewayResponseError("Invalid response"),
            "Сервис кодов временно недоступен. Повтори попытку позже.",
        ),
    ],
)
def test_handle_create_access_code_shows_safe_error(
    error: Exception,
    expected_message: str,
) -> None:
    async def scenario() -> None:
        message = build_message()
        api_gateway_client = FakeApiGatewayClient()
        api_gateway_client.create_access_code.side_effect = error

        await handle_create_access_code(
            message=message,
            api_gateway_client=api_gateway_client,
        )

        message.answer.assert_awaited_once_with(expected_message)

    asyncio.run(scenario())


def test_handle_create_access_code_ignores_missing_telegram_user() -> None:
    async def scenario() -> None:
        message = SimpleNamespace(
            from_user=None,
            answer=AsyncMock(),
        )
        api_gateway_client = FakeApiGatewayClient()

        await handle_create_access_code(
            message=message,
            api_gateway_client=api_gateway_client,
        )

        api_gateway_client.create_access_code.assert_not_awaited()
        message.answer.assert_not_awaited()

    asyncio.run(scenario())


def test_handle_list_pending_review_orders_formats_order_summary() -> None:
    async def scenario() -> None:
        message = build_message()
        api_gateway_client = FakeApiGatewayClient()
        api_gateway_client.get_pending_review_orders.return_value = (
            PendingReviewOrder(
                id=UUID("00000000-0000-0000-0000-000000000040"),
                payment_method="cash",
                total_amount=262300,
                currency="EUR",
                created_at=datetime(2030, 1, 1, 12, 0, tzinfo=UTC),
                delivery_title="Store pickup",
                pickup_point_code="store-1",
                items=(
                    PendingReviewOrderItem(
                        product_title="Pod device",
                        variant_title="Mango, 20 mg",
                        quantity=2,
                    ),
                ),
            ),
        )

        await handle_list_pending_review_orders(
            message=message,
            api_gateway_client=api_gateway_client,
        )

        message.answer.assert_awaited_once_with(
            "Заказ 00000000-0000-0000-0000-000000000040\n"
            "Создан: 01.01.2030 12:00 UTC\n"
            "Оплата: cash\n"
            "Сумма: 2 623.00 EUR\n"
            "Доставка: Store pickup\n"
            "Пункт выдачи: store-1\n"
            "Товары:\n"
            "- 2 x Pod device (Mango, 20 mg)",
        )

    asyncio.run(scenario())


def test_handle_accept_order_sends_admin_actor() -> None:
    async def scenario() -> None:
        message = build_message()
        api_gateway_client = FakeApiGatewayClient()
        order_id = UUID("00000000-0000-0000-0000-000000000040")
        api_gateway_client.accept_order.return_value = AdminOrder(
            id=order_id,
            status="awaiting_payment",
            payment_method="cash",
            payment_status="pending",
        )

        await handle_accept_order(
            message=message,
            api_gateway_client=api_gateway_client,
            order_id=order_id,
        )

        api_gateway_client.accept_order.assert_awaited_once_with(
            order_id=order_id,
            admin=AdminActor(
                telegram_user_id=123,
                telegram_username="mark_admin",
                first_name="Mark",
                last_name=None,
                language_code="ru",
            ),
        )
        message.answer.assert_awaited_once_with(
            "Заказ 00000000-0000-0000-0000-000000000040 принят в обработку.\n"
            "Статус заказа: awaiting_payment.\n"
            "Статус оплаты: pending.",
        )

    asyncio.run(scenario())
