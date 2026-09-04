from datetime import UTC
from uuid import UUID

from aiogram import Router, html
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import Message, User

from app.clients.api_gateway import (
    AdminActor,
    AdminOrder,
    ApiGatewayAuthenticationError,
    ApiGatewayClient,
    ApiGatewayResponseError,
    ApiGatewayUnavailableError,
    PendingReviewOrder,
)
from app.filters.admin import AdminOnly


def build_admin_actor(admin_user: User) -> AdminActor:
    return AdminActor(
        telegram_user_id=admin_user.id,
        telegram_username=admin_user.username,
        first_name=admin_user.first_name,
        last_name=admin_user.last_name,
        language_code=admin_user.language_code,
    )


def parse_order_id(value: str | None) -> UUID | None:
    if value is None:
        return None

    try:
        return UUID(value.strip())
    except ValueError:
        return None


def parse_cancel_command(value: str | None) -> tuple[UUID, str] | None:
    if value is None:
        return None

    parts = value.strip().split(maxsplit=1)
    order_id = parse_order_id(parts[0] if parts else None)
    if order_id is None:
        return None

    return order_id, parts[1] if len(parts) == 2 else "order_rejected"


def format_pending_review_orders(orders: tuple[PendingReviewOrder, ...]) -> str:
    if not orders:
        return "Новых заказов нет."

    sections: list[str] = []
    for order in orders:
        items = "\n".join(
            f"- {item.quantity} x {item.product_title} ({item.variant_title})"
            for item in order.items
        )
        pickup_point = (
            f"\nПункт выдачи: {order.pickup_point_code}"
            if order.pickup_point_code is not None
            else ""
        )
        sections.append(
            "Заказ "
            f"{order.id}\n"
            f"Оплата: {order.payment_method}\n"
            f"Сумма: {order.total_amount} {order.currency}\n"
            f"Доставка: {order.delivery_title}{pickup_point}\n"
            f"Товары:\n{items}",
        )

    result = "\n\n".join(sections)
    return result[:3900]


async def handle_create_access_code(
    message: Message,
    api_gateway_client: ApiGatewayClient,
) -> None:
    admin_user = message.from_user

    if admin_user is None:
        return

    try:
        issued_code = await api_gateway_client.create_access_code(
            admin=build_admin_actor(admin_user),
        )
    except ApiGatewayAuthenticationError:
        await message.answer(
            "Ошибка авторизации внутреннего API. Проверь настройку сервера.",
        )
        return
    except (ApiGatewayUnavailableError, ApiGatewayResponseError):
        await message.answer(
            "Сервис кодов временно недоступен. Повтори попытку позже.",
        )
        return

    expires_at = issued_code.expires_at.astimezone(UTC)

    await message.answer(
        "Код доступа:\n"
        f"{html.code(issued_code.access_code)}\n"
        f"Действует до: {expires_at:%Y-%m-%d %H:%M UTC}",
        parse_mode=ParseMode.HTML,
    )


async def handle_list_pending_review_orders(
    message: Message,
    api_gateway_client: ApiGatewayClient,
) -> None:
    try:
        orders = await api_gateway_client.get_pending_review_orders()
    except ApiGatewayAuthenticationError:
        await message.answer(
            "Ошибка авторизации внутреннего API. Проверь настройку сервера.",
        )
        return
    except (ApiGatewayUnavailableError, ApiGatewayResponseError):
        await message.answer(
            "Сервис заказов временно недоступен. Повтори попытку позже.",
        )
        return

    await message.answer(format_pending_review_orders(orders))


async def handle_accept_order(
    message: Message,
    api_gateway_client: ApiGatewayClient,
    order_id: UUID,
) -> None:
    admin_user = message.from_user
    if admin_user is None:
        return

    try:
        order = await api_gateway_client.accept_order(
            order_id=order_id,
            admin=build_admin_actor(admin_user),
        )
    except ApiGatewayAuthenticationError:
        await message.answer(
            "Ошибка авторизации внутреннего API. Проверь настройку сервера.",
        )
        return
    except ApiGatewayUnavailableError:
        await message.answer(
            "Сервис заказов временно недоступен. Повтори попытку позже.",
        )
        return
    except ApiGatewayResponseError:
        await message.answer("Заказ нельзя принять в обработку.")
        return

    await message.answer(format_accepted_order(order))


async def handle_confirm_cash_payment(
    message: Message,
    api_gateway_client: ApiGatewayClient,
    order_id: UUID,
) -> None:
    admin_user = message.from_user
    if admin_user is None:
        return

    try:
        order = await api_gateway_client.confirm_cash_payment(
            order_id=order_id,
            admin=build_admin_actor(admin_user),
        )
    except ApiGatewayAuthenticationError:
        await message.answer(
            "Ошибка авторизации внутреннего API. Проверь настройку сервера.",
        )
        return
    except ApiGatewayUnavailableError:
        await message.answer(
            "Сервис заказов временно недоступен. Повтори попытку позже.",
        )
        return
    except ApiGatewayResponseError:
        await message.answer("Оплату этого заказа нельзя подтвердить.")
        return

    await message.answer(
        f"Оплата заказа {order.id} подтверждена. Статус: {order.status}.",
    )


async def handle_cancel_order(
    message: Message,
    api_gateway_client: ApiGatewayClient,
    order_id: UUID,
    reason: str,
) -> None:
    admin_user = message.from_user
    if admin_user is None:
        return

    try:
        order = await api_gateway_client.cancel_order(
            order_id=order_id,
            admin=build_admin_actor(admin_user),
            reason=reason,
        )
    except ValueError:
        await message.answer("Причина отмены должна быть от 1 до 128 символов.")
        return
    except ApiGatewayAuthenticationError:
        await message.answer(
            "Ошибка авторизации внутреннего API. Проверь настройку сервера.",
        )
        return
    except ApiGatewayUnavailableError:
        await message.answer(
            "Сервис заказов временно недоступен. Повтори попытку позже.",
        )
        return
    except ApiGatewayResponseError:
        await message.answer("Заказ нельзя отменить.")
        return

    await message.answer(f"Заказ {order.id} отменён.")


def format_accepted_order(order: AdminOrder) -> str:
    payment_status = order.payment_status or "будет создана после выбора оплаты"
    return (
        f"Заказ {order.id} принят в обработку.\n"
        f"Статус заказа: {order.status}.\n"
        f"Статус оплаты: {payment_status}."
    )


def create_admin_router(
    allowed_user_ids: frozenset[int],
    api_gateway_client: ApiGatewayClient,
) -> Router:
    router = Router(name="admin")
    admin_only = AdminOnly(allowed_user_ids)

    router.message.filter(admin_only)
    router.callback_query.filter(admin_only)

    @router.message(CommandStart())
    async def start_admin(message: Message) -> None:
        await message.answer("Панель администратора готова.")

    @router.message(Command("code"))
    async def create_access_code(message: Message) -> None:
        await handle_create_access_code(
            message=message,
            api_gateway_client=api_gateway_client,
        )

    @router.message(Command("new_orders"))
    async def list_new_orders(message: Message) -> None:
        await handle_list_pending_review_orders(
            message=message,
            api_gateway_client=api_gateway_client,
        )

    @router.message(Command("accept_order"))
    async def accept_new_order(
        message: Message,
        command: CommandObject,
    ) -> None:
        order_id = parse_order_id(command.args)
        if order_id is None:
            await message.answer("Укажи ID заказа после команды.")
            return

        await handle_accept_order(
            message=message,
            api_gateway_client=api_gateway_client,
            order_id=order_id,
        )

    @router.message(Command("confirm_cash"))
    async def confirm_order_cash_payment(
        message: Message,
        command: CommandObject,
    ) -> None:
        order_id = parse_order_id(command.args)
        if order_id is None:
            await message.answer("Укажи ID заказа после команды.")
            return

        await handle_confirm_cash_payment(
            message=message,
            api_gateway_client=api_gateway_client,
            order_id=order_id,
        )

    @router.message(Command("cancel_order"))
    async def cancel_existing_order(
        message: Message,
        command: CommandObject,
    ) -> None:
        parsed_command = parse_cancel_command(command.args)
        if parsed_command is None:
            await message.answer("Укажи ID заказа после команды.")
            return

        order_id, reason = parsed_command
        await handle_cancel_order(
            message=message,
            api_gateway_client=api_gateway_client,
            order_id=order_id,
            reason=reason,
        )

    return router
