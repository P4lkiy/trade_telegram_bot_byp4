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
    ApiGatewayAuthenticationError,
    ApiGatewayResponseError,
    ApiGatewayUnavailableError,
    IssuedAccessCode,
    PendingReviewOrder,
    PendingReviewOrderItem,
)
from app.routers.admin import (
    handle_accept_order,
    handle_create_access_code,
    handle_list_pending_review_orders,
)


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
            "Оплата: cash\n"
            "Сумма: 262300 EUR\n"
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
