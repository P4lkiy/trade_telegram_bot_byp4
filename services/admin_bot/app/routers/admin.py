import re
from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from aiogram import F, Router, html
from aiogram.enums import ChatType, ParseMode
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    User,
)

from app.clients.api_gateway import (
    AdminActor,
    AdminOrder,
    AdminOrderBrowsePage,
    AdminOrderDetails,
    AnalyticsOverview,
    ApiGatewayAuthenticationError,
    ApiGatewayClient,
    ApiGatewayConflictError,
    ApiGatewayResponseError,
    ApiGatewayUnavailableError,
    PendingReviewOrder,
)
from app.clients.media_service import MediaServiceClient
from app.filters.admin import AdminOnly
from app.routers.admin_codes import register_admin_code_handlers
from app.routers.admin_settings import register_admin_settings_handlers
from app.routers.delivery_methods import register_delivery_method_handlers
from app.routers.product_browser import register_product_browser_handlers
from app.routers.product_creation import register_product_creation_handlers
from app.routers.product_image_management import register_product_image_handlers
from app.routers.product_variant_management import (
    register_product_variant_management_handlers,
)
from app.routers.product_variants import register_product_variant_handlers
from app.states.admin_workflows import CustomAnalytics, EditTrackingNumber, SearchOrder
from app.ui.admin_menu import MAIN_MENU_TEXT, build_main_menu
from app.ui.rich_messages import edit_menu, send_menu

ANALYTICS_TIMEZONE = ZoneInfo("Europe/Berlin")
ORDER_PAGE_SIZE = 10
DELIVERY_STATUS_LABELS = {
    "pending": "Ожидает подготовки",
    "ready": "Готов к выдаче или отправке",
    "shipped": "Отправлен",
    "delivered": "Получен",
    "canceled": "Отменён",
}
DELIVERY_ACTION_LABELS = {
    "ready": "📦 Подготовить заказ",
    "shipped": "🚚 Отметить отправленным",
    "delivered": "✅ Подтвердить получение",
}
ORDER_BUCKET_TITLES = {
    "awaiting-payment": "Ожидают оплату",
    "paid": "Оплачены",
    "processing": "В обработке",
    "ready": "Готовы к выдаче",
    "completed": "Завершённые",
    "cancelled": "Отменённые",
}

MENU_SCREENS: dict[str, tuple[str, tuple[tuple[str, str], ...], str]] = {
    "orders": (
        "<b>Заказы</b>\nВыберите список или поиск.",
        (
            ("🆕 Новые", "orders-new"),
            ("⏳ Ожидают оплату", "orders-awaiting-payment"),
            ("💳 Оплачены", "orders-paid"),
            ("📦 В обработке", "orders-processing"),
            ("✅ Готовы к выдаче", "orders-ready"),
            ("🏁 Завершённые", "orders-completed"),
            ("🚫 Отменённые", "orders-cancelled"),
            ("🔎 Поиск по номеру", "orders-search"),
        ),
        "main",
    ),
    "products": (
        "<b>Товары</b>\nКаталог, варианты, остатки и фотографии.",
        (
            ("➕ Создать товар", "products-create"),
            ("➕ Добавить вариант", "products-add-variant"),
            ("📚 Все товары", "products-list"),
            ("🔎 Найти товар", "products-search"),
            ("🗃️ Архив", "products-archive"),
        ),
        "main",
    ),
    "access-codes": (
        "<b>Коды доступа</b>\nУправление доступом клиентов.",
        (
            ("➕ Создать код", "codes-create"),
            ("🔎 Найти код", "codes-search"),
            ("🕓 История кодов", "codes-history"),
        ),
        "main",
    ),
    "delivery": (
        "<b>Доставка</b>\nМетоды самовывоза и курьерской доставки.",
        (
            ("➕ Создать метод", "delivery-create"),
            ("🚚 Активные методы", "delivery-list"),
            ("🗃️ Архив", "delivery-archive"),
        ),
        "main",
    ),
    "analytics": (
        "<b>Аналитика</b>\nВыберите период отчёта.",
        (
            ("📅 Сегодня", "analytics-today"),
            ("📆 7 дней", "analytics-week"),
            ("📈 Текущий месяц", "analytics-month"),
            ("📉 Прошлый месяц", "analytics-last-month"),
            ("🗓️ Свой период", "analytics-custom"),
            ("📄 Отчёт: текущий месяц", "analytics-export-current"),
            ("📄 Отчёт: прошлый месяц", "analytics-export-previous"),
        ),
        "main",
    ),
    "settings": (
        "<b>Настройки</b>\nУведомления и профиль администратора.",
        (
            ("🔔 Уведомления", "settings-notifications"),
            ("👤 Профиль администратора", "settings-profile"),
        ),
        "main",
    ),
}


def build_screen_keyboard(
    buttons: tuple[tuple[str, str], ...],
    parent: str,
) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text=label, callback_data=f"admin:{target}")]
        for label, target in buttons
    ]
    rows.append(
        [
            InlineKeyboardButton(text="⬅️ Назад", callback_data=f"admin:{parent}"),
            InlineKeyboardButton(text="🏠 Главное меню", callback_data="admin:main"),
        ]
    )
    return InlineKeyboardMarkup(
        inline_keyboard=rows,
    )


def get_menu_screen(screen: str) -> tuple[str, InlineKeyboardMarkup]:
    if screen == "main":
        return MAIN_MENU_TEXT, build_main_menu()

    menu_screen = MENU_SCREENS.get(screen)
    if menu_screen is None:
        return MAIN_MENU_TEXT, build_main_menu()

    text, buttons, parent = menu_screen
    return text, build_screen_keyboard(buttons, parent)


def build_access_code_duration_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🕐 1 день", callback_data="admin:codes:issue:1"
                ),
                InlineKeyboardButton(
                    text="📅 7 дней", callback_data="admin:codes:issue:7"
                ),
            ],
            [
                InlineKeyboardButton(
                    text="🗓️ 30 дней", callback_data="admin:codes:issue:30"
                ),
            ],
            [
                InlineKeyboardButton(
                    text="⬅️ Назад", callback_data="admin:access-codes"
                ),
                InlineKeyboardButton(
                    text="🏠 Главное меню", callback_data="admin:main"
                ),
            ],
        ]
    )


def build_access_code_confirmation_keyboard(
    days: int, request_id: UUID
) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ Создать код",
                    style="success",
                    callback_data=f"admin:codes:confirm:{days}:{request_id}",
                )
            ],
            [
                InlineKeyboardButton(
                    text="⬅️ Изменить срок", callback_data="admin:codes-create"
                )
            ],
            [InlineKeyboardButton(text="🏠 Главное меню", callback_data="admin:main")],
        ]
    )


def build_issued_access_code_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="➕ Ещё один код", callback_data="admin:codes-create"
                )
            ],
            [
                InlineKeyboardButton(
                    text="⬅️ К кодам доступа", callback_data="admin:access-codes"
                )
            ],
            [InlineKeyboardButton(text="🏠 Главное меню", callback_data="admin:main")],
        ]
    )


async def show_main_menu(message: Message) -> None:
    await send_menu(
        message,
        MAIN_MENU_TEXT,
        parse_mode=ParseMode.HTML,
        reply_markup=build_main_menu(),
    )


async def edit_admin_menu(
    callback: CallbackQuery,
    *,
    text: str,
    reply_markup: InlineKeyboardMarkup,
) -> None:
    await callback.answer()
    if callback.message is None:
        return

    await edit_menu(
        callback.message,
        text,
        parse_mode=ParseMode.HTML,
        reply_markup=reply_markup,
    )


async def issue_access_code_from_callback(
    callback: CallbackQuery,
    api_gateway_client: ApiGatewayClient,
    expires_in_days: int,
    request_id: UUID,
) -> None:
    admin_user = callback.from_user
    if admin_user is None or callback.message is None:
        return

    try:
        await callback.answer()
    except TelegramAPIError:
        pass
    try:
        issued_code = await api_gateway_client.create_access_code(
            admin=build_admin_actor(admin_user),
            expires_in_days=expires_in_days,
            request_id=request_id,
        )
    except ApiGatewayAuthenticationError:
        await edit_menu(
            callback.message,
            "Ошибка авторизации внутреннего API. Проверь настройку сервера.",
            reply_markup=build_screen_keyboard((), "access-codes"),
        )
        return
    except (ApiGatewayUnavailableError, ApiGatewayResponseError):
        await edit_menu(
            callback.message,
            "Сервис кодов временно недоступен. Повтори попытку позже.",
            reply_markup=build_screen_keyboard((), "access-codes"),
        )
        return

    expires_at = issued_code.expires_at.astimezone(UTC)
    await edit_menu(
        callback.message,
        "<b>Код доступа создан</b>\n\n"
        f"{html.code(issued_code.access_code)}\n\n"
        f"Действует до: {expires_at:%d.%m.%Y %H:%M UTC}",
        parse_mode=ParseMode.HTML,
        reply_markup=build_issued_access_code_keyboard(),
    )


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


def parse_delivery_callback(value: str | None, prefix: str) -> tuple[str, UUID] | None:
    if value is None or not value.startswith(prefix):
        return None
    status, separator, raw_order_id = value.removeprefix(prefix).partition(":")
    order_id = parse_order_id(raw_order_id) if separator else None
    if status not in DELIVERY_ACTION_LABELS or order_id is None:
        return None
    return status, order_id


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
            f"Создан: {format_order_created_at(order.created_at)}\n"
            f"Оплата: {order.payment_method}\n"
            f"Сумма: {format_order_money(order.total_amount, order.currency)}\n"
            f"Доставка: {order.delivery_title}{pickup_point}\n"
            f"Товары:\n{items}",
        )

    result = "\n\n".join(sections)
    return result[:3900]


def format_order_money(amount: int, currency: str) -> str:
    major, minor = divmod(amount, 100)
    return f"{major:,}.{minor:02d} {currency}".replace(",", " ")


def format_order_created_at(created_at: datetime) -> str:
    return created_at.astimezone(UTC).strftime("%d.%m.%Y %H:%M UTC")


def build_analytics_period(
    period: str,
    *,
    now: datetime | None = None,
) -> tuple[str, datetime, datetime] | None:
    current_time = now or datetime.now(UTC)
    if current_time.tzinfo is None or current_time.utcoffset() is None:
        raise ValueError("now must be timezone-aware")

    current_time = current_time.astimezone(ANALYTICS_TIMEZONE)
    if period == "today":
        start = current_time.replace(hour=0, minute=0, second=0, microsecond=0)
        return "Сегодня", start.astimezone(UTC), current_time.astimezone(UTC)
    if period == "week":
        return (
            "Последние 7 дней",
            (current_time - timedelta(days=7)).astimezone(UTC),
            current_time.astimezone(UTC),
        )
    if period in {"month", "last-month"}:
        current_month_start = current_time.replace(
            day=1,
            hour=0,
            minute=0,
            second=0,
            microsecond=0,
        )
        if period == "month":
            return (
                "Текущий месяц",
                current_month_start.astimezone(UTC),
                current_time.astimezone(UTC),
            )

        previous_month_end = current_month_start
        previous_month_start = (current_month_start - timedelta(days=1)).replace(day=1)
        return (
            "Прошлый месяц",
            previous_month_start.astimezone(UTC),
            previous_month_end.astimezone(UTC),
        )
    return None


def parse_custom_analytics_dates(
    start_text: str,
    end_text: str,
    *,
    now: datetime | None = None,
) -> tuple[datetime, datetime] | None:
    if not (
        re.fullmatch(r"\d{4}-\d{2}-\d{2}", start_text)
        and re.fullmatch(r"\d{4}-\d{2}-\d{2}", end_text)
    ):
        return None
    try:
        start_date = date.fromisoformat(start_text)
        end_date = date.fromisoformat(end_text)
    except ValueError:
        return None
    current_time = (now or datetime.now(UTC)).astimezone(ANALYTICS_TIMEZONE)
    if end_date < start_date or end_date > current_time.date():
        return None
    if (end_date - start_date).days > 365:
        return None
    period_start = datetime.combine(start_date, datetime.min.time(), ANALYTICS_TIMEZONE)
    next_day = end_date + timedelta(days=1)
    period_end = min(
        datetime.combine(next_day, datetime.min.time(), ANALYTICS_TIMEZONE),
        current_time,
    )
    if period_start >= period_end:
        return None
    return period_start.astimezone(UTC), period_end.astimezone(UTC)


def format_analytics_time(value: datetime) -> str:
    return value.astimezone(ANALYTICS_TIMEZONE).strftime("%d.%m.%Y %H:%M %Z")


def format_analytics_overview(
    *,
    title: str,
    overview: AnalyticsOverview,
) -> str:
    money_lines = [
        (
            f"<b>{html.quote(item.currency)}</b>: "
            f"оплачено {format_order_money(item.paid_amount, item.currency)}; "
            f"товаровая прибыль {format_order_money(item.items_profit_amount, item.currency)}"
        )
        for item in overview.money
    ]
    if not money_lines:
        money_lines.append("Оплаченных заказов за период нет.")

    top_variants = (
        "\n".join(
            (
                f"{index}. {html.quote(item.product_title)} / "
                f"{html.quote(item.variant_title)} — {item.quantity} шт."
            )
            for index, item in enumerate(overview.top_variants, start=1)
        )
        or "Продаж за период нет."
    )
    low_stock = (
        "\n".join(
            (
                f"• {html.quote(item.product_title)} / "
                f"{html.quote(item.variant_title)} — доступно {item.available_quantity}"
            )
            for item in overview.low_stock_variants
        )
        or "Активных вариантов пока нет."
    )

    return (
        f"<b>Аналитика: {html.quote(title)}</b>\n"
        f"Период: {format_analytics_time(overview.period_start)} — "
        f"{format_analytics_time(overview.period_end)}\n\n"
        f"Создано заказов: <b>{overview.orders_created_count}</b>\n"
        f"Отменено: <b>{overview.orders_canceled_count}</b>\n"
        f"Сейчас на проверке: <b>{overview.pending_review_count}</b>\n"
        f"Сейчас ожидают оплату: <b>{overview.awaiting_payment_count}</b>\n\n"
        f"<b>Деньги</b>\n{'\n'.join(money_lines)}\n\n"
        f"<b>Топ вариантов</b>\n{top_variants}\n\n"
        f"<b>Остатки</b>\n{low_stock}"
    )


def build_analytics_overview_keyboard(period: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🔄 Обновить", callback_data=f"admin:analytics-{period}"
                ),
            ],
            [
                InlineKeyboardButton(
                    text="⬅️ К периодам", callback_data="admin:analytics"
                ),
                InlineKeyboardButton(
                    text="🏠 Главное меню", callback_data="admin:main"
                ),
            ],
        ]
    )


async def show_analytics_overview(
    callback: CallbackQuery,
    api_gateway_client: ApiGatewayClient,
    period: str,
) -> None:
    selected_period = build_analytics_period(period)
    if selected_period is None:
        await callback.answer("Некорректный период", show_alert=True)
        return

    title, period_start, period_end = selected_period
    try:
        overview = await api_gateway_client.get_analytics_overview(
            period_start=period_start,
            period_end=period_end,
        )
    except ApiGatewayAuthenticationError:
        await callback.answer("Ошибка авторизации API", show_alert=True)
        return
    except (ApiGatewayUnavailableError, ApiGatewayResponseError):
        await callback.answer("Сервис аналитики временно недоступен", show_alert=True)
        return

    await edit_admin_menu(
        callback,
        text=format_analytics_overview(title=title, overview=overview),
        reply_markup=build_analytics_overview_keyboard(period),
    )


def format_order_details(order: AdminOrderDetails) -> str:
    items = "\n".join(
        f"- {item.quantity} x {item.product_title} ({item.variant_title})"
        for item in order.items
    )
    payment_status = order.payment_status or "не создана"
    recipient_name = order.recipient_name or "не указано"
    recipient_phone = order.recipient_phone or "не указан"
    address = order.address or "не указан"
    tracking = (
        f"Трек-номер: {html.quote(order.tracking_number)}\n"
        if order.tracking_number is not None
        else ""
    )
    return (
        f"<b>Заказ #{order.id.hex[:8].upper()}</b>\n\n"
        f"Создан: {format_order_created_at(order.created_at)}\n"
        f"Статус: {html.quote(order.status)}\n"
        f"Оплата: {html.quote(order.payment_method)} ({html.quote(payment_status)})\n"
        f"Сумма: {format_order_money(order.total_amount, html.quote(order.currency))}\n\n"
        f"<b>Доставка</b>\n"
        f"Метод: {html.quote(order.delivery_title)}\n"
        f"Статус: {html.quote(DELIVERY_STATUS_LABELS.get(order.delivery_status, order.delivery_status))}\n"
        f"{tracking}\n"
        f"<b>Получатель</b>\n"
        f"Имя: {html.quote(recipient_name)}\n"
        f"Телефон: {html.quote(recipient_phone)}\n"
        f"Адрес: {html.quote(address)}\n\n"
        f"<b>Товары</b>\n{html.quote(items)}"
    )


def build_order_list_keyboard(
    orders: tuple[PendingReviewOrder, ...],
) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text=(
                    f"📦 #{order.id.hex[:8].upper()} · "
                    f"{format_order_money(order.total_amount, order.currency)}"
                ),
                callback_data=f"admin:order:{order.id}",
            )
        ]
        for order in orders
    ]
    rows.append(
        [
            InlineKeyboardButton(text="⬅️ Назад", callback_data="admin:orders"),
            InlineKeyboardButton(text="🏠 Главное меню", callback_data="admin:main"),
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def build_order_browse_keyboard(
    page: AdminOrderBrowsePage,
    *,
    bucket: str | None,
    offset: int,
) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text=(
                    f"📦 #{order.id.hex[:8].upper()} · "
                    f"{format_order_money(order.total_amount, order.currency)}"
                ),
                callback_data=f"admin:order:{order.id}",
            )
        ]
        for order in page.items
    ]
    if bucket is not None:
        navigation = []
        if offset:
            navigation.append(
                InlineKeyboardButton(
                    text="⬅️ Предыдущие",
                    callback_data=f"admin:orders-page:{bucket}:{max(0, offset - ORDER_PAGE_SIZE)}",
                )
            )
        if page.has_more:
            navigation.append(
                InlineKeyboardButton(
                    text="Следующие ➡️",
                    callback_data=f"admin:orders-page:{bucket}:{offset + ORDER_PAGE_SIZE}",
                )
            )
        if navigation:
            rows.append(navigation)
    rows.append(
        [
            InlineKeyboardButton(text="⬅️ К заказам", callback_data="admin:orders"),
            InlineKeyboardButton(text="🏠 Главное меню", callback_data="admin:main"),
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def show_order_browse_page(
    callback: CallbackQuery,
    api_gateway_client: ApiGatewayClient,
    *,
    bucket: str,
    offset: int = 0,
) -> None:
    try:
        page = await api_gateway_client.browse_orders(
            bucket=bucket, offset=offset, limit=ORDER_PAGE_SIZE
        )
    except ApiGatewayAuthenticationError:
        await callback.answer("Ошибка авторизации API", show_alert=True)
        return
    except (ApiGatewayUnavailableError, ApiGatewayResponseError):
        await callback.answer("Сервис заказов временно недоступен", show_alert=True)
        return

    title = ORDER_BUCKET_TITLES[bucket]
    text = f"<b>{title}</b>\nВыберите заказ."
    if not page.items:
        text = f"<b>{title}</b>\nЗаказов пока нет."
    await edit_admin_menu(
        callback,
        text=text,
        reply_markup=build_order_browse_keyboard(page, bucket=bucket, offset=offset),
    )


def next_delivery_status(delivery_kind: str, current_status: str) -> str | None:
    if delivery_kind == "pickup":
        return {"pending": "ready", "ready": "delivered"}.get(current_status)
    if delivery_kind in {"courier", "postal"}:
        return {
            "pending": "ready",
            "ready": "shipped",
            "shipped": "delivered",
        }.get(current_status)
    return None


def build_order_details_keyboard(
    order_id: UUID,
    *,
    order_status: str | None = None,
    payment_method: str | None = None,
    delivery_kind: str | None = None,
    delivery_status: str | None = None,
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = [
        [
            InlineKeyboardButton(
                text="🔄 Обновить", callback_data=f"admin:order:{order_id}"
            )
        ]
    ]

    if order_status in {None, "pending_review"}:
        rows.append(
            [
                InlineKeyboardButton(
                    text="✅ Принять в обработку",
                    style="success",
                    callback_data=f"admin:order-action:accept:{order_id}",
                )
            ]
        )

    if order_status in {None, "awaiting_payment"} and payment_method in {None, "cash"}:
        rows.append(
            [
                InlineKeyboardButton(
                    text="💶 Подтвердить наличную оплату",
                    style="success",
                    callback_data=f"admin:order-action:cash:{order_id}",
                )
            ]
        )

    if order_status in {None, "pending_review", "awaiting_payment"}:
        rows.append(
            [
                InlineKeyboardButton(
                    text="🚫 Отменить заказ",
                    style="danger",
                    callback_data=f"admin:order-cancel:{order_id}",
                )
            ]
        )

    next_status = (
        next_delivery_status(delivery_kind, delivery_status)
        if delivery_kind is not None and delivery_status is not None
        else None
    )
    if order_status == "paid" and next_status is not None:
        rows.append(
            [
                InlineKeyboardButton(
                    text=DELIVERY_ACTION_LABELS[next_status],
                    callback_data=f"ad:d:q:{next_status}:{order_id}",
                )
            ]
        )

    if delivery_kind in {"courier", "postal"} and delivery_status in {
        "shipped",
        "delivered",
    }:
        rows.append(
            [
                InlineKeyboardButton(
                    text="🏷 Трек-номер",
                    callback_data=f"ad:d:t:{order_id}",
                )
            ]
        )

    rows.append(
        [
            InlineKeyboardButton(text="⬅️ К заказам", callback_data="admin:orders"),
            InlineKeyboardButton(text="🏠 Главное меню", callback_data="admin:main"),
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def build_delivery_confirmation_keyboard(
    order_id: UUID, next_status: str
) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=DELIVERY_ACTION_LABELS[next_status],
                    callback_data=f"ad:d:y:{next_status}:{order_id}",
                    style="success",
                )
            ],
            [
                InlineKeyboardButton(
                    text="⬅️ Назад к заказу", callback_data=f"admin:order:{order_id}"
                )
            ],
        ]
    )


def build_order_cancel_confirmation_keyboard(order_id: UUID) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🚫 Да, отменить заказ",
                    style="danger",
                    callback_data=f"admin:order-cancel-confirm:{order_id}",
                )
            ],
            [
                InlineKeyboardButton(
                    text="⬅️ Назад к заказу",
                    callback_data=f"admin:order:{order_id}",
                )
            ],
        ]
    )


async def show_pending_review_orders(
    callback: CallbackQuery,
    api_gateway_client: ApiGatewayClient,
) -> None:
    try:
        orders = await api_gateway_client.get_pending_review_orders()
    except ApiGatewayAuthenticationError:
        await callback.answer("Ошибка авторизации API", show_alert=True)
        return
    except (ApiGatewayUnavailableError, ApiGatewayResponseError):
        await callback.answer("Сервис заказов временно недоступен", show_alert=True)
        return

    text = "<b>Новые заказы</b>\nВыберите заказ для просмотра."
    if not orders:
        text = "<b>Новые заказы</b>\nСейчас новых заказов нет."

    await edit_admin_menu(
        callback,
        text=text,
        reply_markup=build_order_list_keyboard(orders),
    )


async def show_order_details(
    callback: CallbackQuery,
    api_gateway_client: ApiGatewayClient,
    order_id: UUID,
    *,
    notice: str | None = None,
) -> None:
    try:
        order = await api_gateway_client.get_order_details(order_id)
    except ApiGatewayAuthenticationError:
        if notice is not None:
            await show_delivery_update_fallback(callback, order_id, notice)
            return
        await callback.answer("Ошибка авторизации API", show_alert=True)
        return
    except ApiGatewayUnavailableError:
        if notice is not None:
            await show_delivery_update_fallback(callback, order_id, notice)
            return
        await callback.answer("Сервис заказов временно недоступен", show_alert=True)
        return
    except ApiGatewayResponseError:
        if notice is not None:
            await show_delivery_update_fallback(callback, order_id, notice)
            return
        await callback.answer("Заказ недоступен", show_alert=True)
        return

    await edit_admin_menu(
        callback,
        text=(f"<b>{html.quote(notice)}</b>\n\n" if notice is not None else "")
        + format_order_details(order),
        reply_markup=build_order_details_keyboard(
            order.id,
            order_status=order.status,
            payment_method=order.payment_method,
            delivery_kind=order.delivery_kind,
            delivery_status=order.delivery_status,
        ),
    )


async def show_delivery_update_fallback(
    callback: CallbackQuery, order_id: UUID, notice: str
) -> None:
    await edit_admin_menu(
        callback,
        text=(
            f"<b>{html.quote(notice)}</b>\n\n"
            "Карточку сейчас не удалось обновить. Нажмите «Обновить»."
        ),
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="🔄 Обновить", callback_data=f"admin:order:{order_id}"
                    )
                ],
                [
                    InlineKeyboardButton(
                        text="⬅️ К заказам", callback_data="admin:orders"
                    )
                ],
            ]
        ),
    )


async def perform_order_action(
    callback: CallbackQuery,
    api_gateway_client: ApiGatewayClient,
    order_id: UUID,
    action: str,
) -> None:
    admin_user = callback.from_user
    if admin_user is None or callback.message is None:
        return

    try:
        if action == "accept":
            order = await api_gateway_client.accept_order(
                order_id=order_id,
                admin=build_admin_actor(admin_user),
            )
            result_text = "Заказ принят в обработку."
        elif action == "cash":
            order = await api_gateway_client.confirm_cash_payment(
                order_id=order_id,
                admin=build_admin_actor(admin_user),
            )
            result_text = "Наличная оплата подтверждена."
        elif action == "cancel":
            order = await api_gateway_client.cancel_order(
                order_id=order_id,
                admin=build_admin_actor(admin_user),
            )
            result_text = "Заказ отменён."
        else:
            await callback.answer("Некорректное действие", show_alert=True)
            return
    except ApiGatewayAuthenticationError:
        await callback.answer("Ошибка авторизации API", show_alert=True)
        return
    except ApiGatewayUnavailableError:
        await callback.answer("Сервис заказов временно недоступен", show_alert=True)
        return
    except ApiGatewayResponseError:
        await callback.answer(
            "Действие сейчас недоступно для этого заказа", show_alert=True
        )
        return

    await show_order_details(
        callback,
        api_gateway_client,
        order.id,
        notice=result_text,
    )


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
    media_service_client: MediaServiceClient,
    media_max_images_per_variant: int,
    media_max_image_bytes: int,
) -> Router:
    router = Router(name="admin")
    admin_only = AdminOnly(allowed_user_ids)

    router.message.filter(admin_only)
    router.callback_query.filter(admin_only)

    @router.message(CommandStart())
    async def start_admin(message: Message) -> None:
        await show_main_menu(message)

    @router.message(Command("menu"))
    async def open_admin_menu(message: Message) -> None:
        await show_main_menu(message)

    @router.callback_query(F.data == "admin:orders-new")
    async def open_new_orders(callback: CallbackQuery) -> None:
        await show_pending_review_orders(callback, api_gateway_client)

    @router.callback_query(
        F.data.in_({f"admin:orders-{bucket}" for bucket in ORDER_BUCKET_TITLES})
    )
    async def open_order_bucket(callback: CallbackQuery) -> None:
        bucket = (callback.data or "").removeprefix("admin:orders-")
        await show_order_browse_page(callback, api_gateway_client, bucket=bucket)

    @router.callback_query(F.data.startswith("admin:orders-page:"))
    async def open_order_page(callback: CallbackQuery) -> None:
        parts = (callback.data or "").split(":")
        if len(parts) != 4 or parts[2] not in ORDER_BUCKET_TITLES:
            await callback.answer("Некорректная страница", show_alert=True)
            return
        try:
            offset = int(parts[3])
        except ValueError:
            await callback.answer("Некорректная страница", show_alert=True)
            return
        if offset < 0 or offset > 10000 or offset % ORDER_PAGE_SIZE:
            await callback.answer("Некорректная страница", show_alert=True)
            return
        await show_order_browse_page(
            callback, api_gateway_client, bucket=parts[2], offset=offset
        )

    @router.callback_query(F.data == "admin:orders-search")
    async def request_order_number(callback: CallbackQuery, state: FSMContext) -> None:
        await state.clear()
        await state.set_state(SearchOrder.query)
        await edit_admin_menu(
            callback,
            text="<b>Поиск заказа</b>\nОтправьте короткий номер (8 символов) или полный UUID.",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [
                        InlineKeyboardButton(
                            text="✖️ Отменить",
                            callback_data="admin:orders-search-cancel",
                        )
                    ]
                ]
            ),
        )

    @router.callback_query(F.data == "admin:orders-search-cancel")
    async def cancel_order_search(callback: CallbackQuery, state: FSMContext) -> None:
        await state.clear()
        text, keyboard = get_menu_screen("orders")
        await edit_admin_menu(callback, text=text, reply_markup=keyboard)

    @router.message(SearchOrder.query, F.text)
    async def search_order(message: Message, state: FSMContext) -> None:
        query = (message.text or "").strip()
        if not (
            re.fullmatch(r"[0-9a-fA-F]{8}", query)
            or (len(query) == 36 and parse_order_id(query) is not None)
        ):
            await message.answer(
                "Введите 8 шестнадцатеричных символов или полный UUID заказа."
            )
            return
        try:
            page = await api_gateway_client.browse_orders(
                query=query, limit=ORDER_PAGE_SIZE
            )
        except ApiGatewayAuthenticationError:
            await message.answer("Ошибка авторизации API.")
            return
        except (ApiGatewayUnavailableError, ApiGatewayResponseError):
            await message.answer("Сервис заказов временно недоступен. Повторите позже.")
            return
        await state.clear()
        await send_menu(
            message,
            "<b>Результаты поиска</b>\nВыберите заказ."
            if page.items
            else "<b>Результаты поиска</b>\nНичего не найдено.",
            parse_mode=ParseMode.HTML,
            reply_markup=build_order_browse_keyboard(page, bucket=None, offset=0),
        )

    @router.callback_query(
        F.data.in_(
            {
                "admin:analytics-today",
                "admin:analytics-week",
                "admin:analytics-month",
                "admin:analytics-last-month",
            }
        )
    )
    async def open_analytics_period(callback: CallbackQuery) -> None:
        period = (callback.data or "").removeprefix("admin:analytics-")
        await show_analytics_overview(callback, api_gateway_client, period)

    @router.callback_query(
        F.data.in_(
            {"admin:analytics-export-current", "admin:analytics-export-previous"}
        )
    )
    async def export_monthly_audit(callback: CallbackQuery) -> None:
        if callback.message is None or callback.message.chat.type != ChatType.PRIVATE:
            await callback.answer(
                "Отчёт доступен только в личном чате", show_alert=True
            )
            return
        local_now = datetime.now(ANALYTICS_TIMEZONE)
        selected = (
            local_now
            if callback.data == "admin:analytics-export-current"
            else local_now.replace(day=1) - timedelta(days=1)
        )
        try:
            document = await api_gateway_client.download_monthly_audit(
                year=selected.year, month=selected.month
            )
        except ApiGatewayAuthenticationError:
            await callback.answer("Ошибка авторизации API", show_alert=True)
            return
        except (ApiGatewayUnavailableError, ApiGatewayResponseError):
            await callback.answer("Не удалось получить отчёт", show_alert=True)
            return
        try:
            await callback.message.answer_document(
                BufferedInputFile(
                    document,
                    filename=f"monthly-audit-{selected.year:04d}-{selected.month:02d}.csv",
                ),
                caption=(
                    f"Оплаченные заказы за {selected.month:02d}.{selected.year}. "
                    "Суммы указаны в минимальных единицах валюты."
                ),
            )
        except TelegramAPIError:
            await callback.answer("Не удалось отправить файл", show_alert=True)
            return
        await callback.answer("Отчёт отправлен")

    @router.callback_query(F.data == "admin:analytics-custom")
    async def request_analytics_start(
        callback: CallbackQuery, state: FSMContext
    ) -> None:
        await state.clear()
        await state.set_state(CustomAnalytics.start_date)
        await edit_admin_menu(
            callback,
            text="<b>Свой период</b>\nВведите начальную дату в формате YYYY-MM-DD.",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [
                        InlineKeyboardButton(
                            text="✖️ Отменить",
                            callback_data="admin:analytics-custom-cancel",
                        )
                    ]
                ]
            ),
        )

    @router.callback_query(F.data == "admin:analytics-custom-cancel")
    async def cancel_custom_analytics(
        callback: CallbackQuery, state: FSMContext
    ) -> None:
        await state.clear()
        text, keyboard = get_menu_screen("analytics")
        await edit_admin_menu(callback, text=text, reply_markup=keyboard)

    @router.message(CustomAnalytics.start_date, F.text)
    async def receive_analytics_start(message: Message, state: FSMContext) -> None:
        raw_date = (message.text or "").strip()
        try:
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw_date):
                raise ValueError
            selected = date.fromisoformat(raw_date)
        except ValueError:
            await message.answer("Введите дату в формате YYYY-MM-DD.")
            return
        if selected > datetime.now(ANALYTICS_TIMEZONE).date():
            await message.answer("Начальная дата не может быть в будущем.")
            return
        await state.update_data(start_date=raw_date)
        await state.set_state(CustomAnalytics.end_date)
        await send_menu(
            message,
            "Введите конечную дату YYYY-MM-DD включительно (не более 366 дней).",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [
                        InlineKeyboardButton(
                            text="✖️ Отменить",
                            callback_data="admin:analytics-custom-cancel",
                        )
                    ]
                ]
            ),
        )

    @router.message(CustomAnalytics.end_date, F.text)
    async def receive_analytics_end(message: Message, state: FSMContext) -> None:
        data = await state.get_data()
        start_text = data.get("start_date", "")
        end_text = (message.text or "").strip()
        period = parse_custom_analytics_dates(start_text, end_text)
        if period is None:
            await message.answer(
                "Проверьте даты: YYYY-MM-DD, конец не раньше начала и не более 366 дней."
            )
            return
        try:
            overview = await api_gateway_client.get_analytics_overview(
                period_start=period[0], period_end=period[1]
            )
        except ApiGatewayAuthenticationError:
            await message.answer("Ошибка авторизации API.")
            return
        except (ApiGatewayUnavailableError, ApiGatewayResponseError):
            await message.answer(
                "Аналитика временно недоступна. Повторите отправку конечной даты."
            )
            return
        await state.clear()
        await send_menu(
            message,
            format_analytics_overview(
                title=f"{start_text} — {end_text}", overview=overview
            ),
            parse_mode=ParseMode.HTML,
            reply_markup=build_screen_keyboard((), "analytics"),
        )

    @router.callback_query(F.data == "admin:codes-create")
    async def choose_access_code_duration(callback: CallbackQuery) -> None:
        await edit_admin_menu(
            callback,
            text="<b>Создать код доступа</b>\nВыберите срок действия.",
            reply_markup=build_access_code_duration_keyboard(),
        )

    @router.callback_query(F.data.startswith("admin:codes:issue:"))
    async def confirm_access_code_duration(callback: CallbackQuery) -> None:
        raw_days = (
            callback.data.removeprefix("admin:codes:issue:") if callback.data else ""
        )
        if raw_days not in {"1", "7", "30"}:
            await callback.answer("Некорректный срок", show_alert=True)
            return

        await edit_admin_menu(
            callback,
            text=(f"<b>Подтвердите создание кода</b>\nСрок действия: {raw_days} дн."),
            reply_markup=build_access_code_confirmation_keyboard(
                int(raw_days), uuid4()
            ),
        )

    @router.callback_query(F.data.startswith("admin:codes:confirm:"))
    async def confirm_access_code(callback: CallbackQuery) -> None:
        raw_request = (
            callback.data.removeprefix("admin:codes:confirm:") if callback.data else ""
        )
        raw_days, separator, raw_request_id = raw_request.partition(":")
        if raw_days not in {"1", "7", "30"}:
            await callback.answer("Некорректный срок", show_alert=True)
            return
        try:
            request_id = UUID(raw_request_id) if separator else None
        except ValueError:
            request_id = None
        if request_id is None:
            await callback.answer("Некорректный запрос", show_alert=True)
            return

        await issue_access_code_from_callback(
            callback,
            api_gateway_client,
            expires_in_days=int(raw_days),
            request_id=request_id,
        )

    @router.callback_query(F.data.regexp(r"^admin:order:[0-9a-f-]{36}$"))
    async def open_order(callback: CallbackQuery) -> None:
        raw_order_id = (
            callback.data.removeprefix("admin:order:") if callback.data else ""
        )
        order_id = parse_order_id(raw_order_id)
        if order_id is None:
            await callback.answer("Некорректный номер заказа", show_alert=True)
            return

        await show_order_details(callback, api_gateway_client, order_id)

    @router.callback_query(F.data.startswith("ad:d:q:"))
    async def request_delivery_status_change(callback: CallbackQuery) -> None:
        parsed = parse_delivery_callback(callback.data, "ad:d:q:")
        if parsed is None:
            await callback.answer("Некорректное действие", show_alert=True)
            return
        next_status, order_id = parsed

        try:
            order = await api_gateway_client.get_order_details(order_id)
        except ApiGatewayAuthenticationError:
            await callback.answer("Ошибка авторизации API", show_alert=True)
            return
        except (ApiGatewayUnavailableError, ApiGatewayResponseError):
            await callback.answer("Заказ временно недоступен", show_alert=True)
            return

        if (
            order.status != "paid"
            or next_delivery_status(order.delivery_kind, order.delivery_status)
            != next_status
        ):
            await callback.answer(
                "Статус заказа изменился. Обновите карточку.", show_alert=True
            )
            return

        await edit_admin_menu(
            callback,
            text=(
                f"<b>Изменить статус доставки?</b>\n\n"
                f"Заказ #{order.id.hex[:8].upper()}\n"
                f"Новый статус: {html.quote(DELIVERY_STATUS_LABELS[next_status])}\n\n"
                "Клиент получит уведомление об изменении статуса."
            ),
            reply_markup=build_delivery_confirmation_keyboard(order_id, next_status),
        )

    @router.callback_query(F.data.startswith("ad:d:y:"))
    async def confirm_delivery_status_change(callback: CallbackQuery) -> None:
        parsed = parse_delivery_callback(callback.data, "ad:d:y:")
        if parsed is None or callback.from_user is None:
            await callback.answer("Некорректное действие", show_alert=True)
            return
        next_status, order_id = parsed
        try:
            await api_gateway_client.update_order_delivery_status(
                order_id=order_id,
                admin=build_admin_actor(callback.from_user),
                status=next_status,
            )
        except ApiGatewayAuthenticationError:
            await callback.answer("Ошибка авторизации API", show_alert=True)
            return
        except ApiGatewayConflictError:
            await show_order_details(
                callback,
                api_gateway_client,
                order_id,
                notice="Статус заказа уже изменился. Проверьте карточку.",
            )
            return
        except (ApiGatewayUnavailableError, ApiGatewayResponseError):
            await callback.answer(
                "Не удалось изменить статус доставки", show_alert=True
            )
            return

        await show_order_details(
            callback,
            api_gateway_client,
            order_id,
            notice=f"Статус доставки: {DELIVERY_STATUS_LABELS[next_status]}.",
        )

    @router.callback_query(F.data.startswith("ad:d:t:"))
    async def request_tracking_number(
        callback: CallbackQuery, state: FSMContext
    ) -> None:
        order_id = parse_order_id((callback.data or "").removeprefix("ad:d:t:"))
        if order_id is None:
            await callback.answer("Некорректный заказ", show_alert=True)
            return
        try:
            order = await api_gateway_client.get_order_details(order_id)
        except ApiGatewayAuthenticationError:
            await callback.answer("Ошибка авторизации API", show_alert=True)
            return
        except (ApiGatewayUnavailableError, ApiGatewayResponseError):
            await callback.answer("Заказ временно недоступен", show_alert=True)
            return
        if order.delivery_kind not in {
            "courier",
            "postal",
        } or order.delivery_status not in {"shipped", "delivered"}:
            await callback.answer("Трек-номер сейчас недоступен", show_alert=True)
            return
        await state.clear()
        await state.update_data(order_id=str(order_id))
        await state.set_state(EditTrackingNumber.value)
        await edit_admin_menu(
            callback,
            text="<b>Трек-номер</b>\nОтправьте номер отправления (до 128 символов).",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [InlineKeyboardButton(text="✖️ Отменить", callback_data="ad:d:tc")]
                ]
            ),
        )

    @router.callback_query(EditTrackingNumber.value, F.data == "ad:d:tc")
    async def cancel_tracking_number(
        callback: CallbackQuery, state: FSMContext
    ) -> None:
        data = await state.get_data()
        await state.clear()
        order_id = parse_order_id(data.get("order_id"))
        if order_id is None:
            await callback.answer("Сценарий отменён")
            return
        await show_order_details(callback, api_gateway_client, order_id)

    @router.message(EditTrackingNumber.value, F.text)
    async def save_tracking_number(message: Message, state: FSMContext) -> None:
        tracking_number = (message.text or "").strip()
        if not 1 <= len(tracking_number) <= 128 or any(
            ord(character) < 32 for character in tracking_number
        ):
            await message.answer(
                "Введите трек-номер от 1 до 128 символов без переносов строк."
            )
            return
        data = await state.get_data()
        order_id = parse_order_id(data.get("order_id"))
        if order_id is None or message.from_user is None:
            await state.clear()
            await message.answer("Сценарий истёк. Откройте заказ заново.")
            return
        try:
            current = await api_gateway_client.get_order_details(order_id)
            if current.delivery_kind not in {
                "courier",
                "postal",
            } or current.delivery_status not in {"shipped", "delivered"}:
                await state.clear()
                await message.answer(
                    "Статус доставки изменился. Откройте заказ заново."
                )
                return
            await api_gateway_client.update_order_delivery_status(
                order_id=order_id,
                admin=build_admin_actor(message.from_user),
                status=current.delivery_status,
                tracking_number=tracking_number,
            )
        except ApiGatewayAuthenticationError:
            await message.answer("Ошибка авторизации API")
            return
        except ApiGatewayConflictError:
            await message.answer("Заказ изменился. Откройте его заново.")
            return
        except (ApiGatewayUnavailableError, ApiGatewayResponseError):
            await message.answer("Не удалось сохранить трек-номер. Повторите ввод.")
            return
        await state.clear()
        try:
            updated = await api_gateway_client.get_order_details(order_id)
        except (
            ApiGatewayAuthenticationError,
            ApiGatewayUnavailableError,
            ApiGatewayResponseError,
        ):
            await send_menu(
                message,
                "Трек-номер сохранён. Карточка сейчас недоступна.",
                reply_markup=InlineKeyboardMarkup(
                    inline_keyboard=[
                        [
                            InlineKeyboardButton(
                                text="🔄 Открыть заказ",
                                callback_data=f"admin:order:{order_id}",
                            )
                        ]
                    ]
                ),
            )
            return
        await send_menu(
            message,
            "<b>Трек-номер сохранён</b>\n\n" + format_order_details(updated),
            parse_mode=ParseMode.HTML,
            reply_markup=build_order_details_keyboard(
                updated.id,
                order_status=updated.status,
                payment_method=updated.payment_method,
                delivery_kind=updated.delivery_kind,
                delivery_status=updated.delivery_status,
            ),
        )

    @router.callback_query(F.data.startswith("admin:order-action:"))
    async def apply_order_action(callback: CallbackQuery) -> None:
        raw_parts = (callback.data or "").split(":")
        if len(raw_parts) != 4:
            await callback.answer("Некорректное действие", show_alert=True)
            return

        _, _, action, raw_order_id = raw_parts
        order_id = parse_order_id(raw_order_id)
        if order_id is None:
            await callback.answer("Некорректный номер заказа", show_alert=True)
            return

        await perform_order_action(callback, api_gateway_client, order_id, action)

    @router.callback_query(F.data.startswith("admin:order-cancel-confirm:"))
    async def confirm_order_cancel(callback: CallbackQuery) -> None:
        raw_order_id = (callback.data or "").removeprefix("admin:order-cancel-confirm:")
        order_id = parse_order_id(raw_order_id)
        if order_id is None:
            await callback.answer("Некорректный номер заказа", show_alert=True)
            return

        await perform_order_action(callback, api_gateway_client, order_id, "cancel")

    @router.callback_query(F.data.startswith("admin:order-cancel:"))
    async def request_order_cancel(callback: CallbackQuery) -> None:
        raw_order_id = (callback.data or "").removeprefix("admin:order-cancel:")
        order_id = parse_order_id(raw_order_id)
        if order_id is None:
            await callback.answer("Некорректный номер заказа", show_alert=True)
            return

        await edit_admin_menu(
            callback,
            text=(
                "<b>Отменить заказ?</b>\n\n"
                "Это действие освободит зарезервированный остаток."
            ),
            reply_markup=build_order_cancel_confirmation_keyboard(order_id),
        )

    register_product_variant_handlers(
        router=router,
        api_gateway_client=api_gateway_client,
        media_service_client=media_service_client,
        max_images=media_max_images_per_variant,
        max_image_bytes=media_max_image_bytes,
    )
    register_product_creation_handlers(
        router=router,
        api_gateway_client=api_gateway_client,
        media_service_client=media_service_client,
        max_images=media_max_images_per_variant,
        max_image_bytes=media_max_image_bytes,
    )
    register_product_browser_handlers(
        router=router,
        api_gateway_client=api_gateway_client,
    )
    register_product_image_handlers(
        router=router,
        api_gateway_client=api_gateway_client,
        media_service_client=media_service_client,
        max_image_bytes=media_max_image_bytes,
        max_images=media_max_images_per_variant,
    )
    register_product_variant_management_handlers(
        router=router,
        api_gateway_client=api_gateway_client,
        media_service_client=media_service_client,
        max_image_bytes=media_max_image_bytes,
    )
    register_delivery_method_handlers(
        router=router,
        api_gateway_client=api_gateway_client,
    )
    register_admin_code_handlers(router, api_gateway_client)
    register_admin_settings_handlers(router, api_gateway_client)

    @router.callback_query(F.data.startswith("admin:"))
    async def open_admin_section(callback: CallbackQuery) -> None:
        section = callback.data.removeprefix("admin:") if callback.data else ""
        text, reply_markup = get_menu_screen(section)
        await edit_admin_menu(
            callback,
            text=text,
            reply_markup=reply_markup,
        )

    @router.message(Command("code"))
    async def create_access_code(message: Message) -> None:
        await send_menu(
            message,
            "<b>Создать код доступа</b>\nВыберите срок действия.",
            parse_mode=ParseMode.HTML,
            reply_markup=build_access_code_duration_keyboard(),
        )

    @router.message(Command("new_orders"))
    async def list_new_orders_command(message: Message) -> None:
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
