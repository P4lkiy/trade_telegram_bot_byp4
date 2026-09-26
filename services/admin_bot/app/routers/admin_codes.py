from datetime import UTC, datetime
from uuid import UUID

from aiogram import F, Router, html
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramAPIError
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from app.clients.api_gateway import (
    AccessCodePage,
    AccessCodeRecord,
    ApiGatewayAuthenticationError,
    ApiGatewayClient,
    ApiGatewayResponseError,
    ApiGatewayUnavailableError,
)
from app.states.admin_workflows import SearchAccessCode

PAGE_SIZE = 10


def back_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="⬅️ К кодам", callback_data="admin:access-codes"
                )
            ],
            [InlineKeyboardButton(text="🏠 Главное меню", callback_data="admin:main")],
        ]
    )


def codes_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="➕ Создать код", callback_data="admin:codes-create"
                )
            ],
            [
                InlineKeyboardButton(
                    text="🔎 Найти код", callback_data="admin:codes-search"
                )
            ],
            [
                InlineKeyboardButton(
                    text="🕓 История кодов", callback_data="admin:codes-history"
                )
            ],
            [InlineKeyboardButton(text="🏠 Главное меню", callback_data="admin:main")],
        ]
    )


def format_code_status(record: AccessCodeRecord) -> str:
    if record.status == "active" and record.expires_at <= datetime.now(UTC):
        return "Истёк"
    return {
        "active": "Активен",
        "redeemed": "Использован",
        "revoked": "Отозван",
    }.get(record.status, record.status)


def format_code_record(record: AccessCodeRecord) -> str:
    lines = [
        f"<b>Код #{record.id.hex[:8].upper()}</b>",
        f"ID: {html.code(str(record.id))}",
        f"Статус: {html.quote(format_code_status(record))}",
        f"Создан: {record.created_at.astimezone(UTC):%d.%m.%Y %H:%M UTC}",
        f"Действует до: {record.expires_at.astimezone(UTC):%d.%m.%Y %H:%M UTC}",
    ]
    if record.redeemed_at is not None:
        lines.append(
            f"Активирован: {record.redeemed_at.astimezone(UTC):%d.%m.%Y %H:%M UTC}"
        )
    if record.redeemed_by_telegram_user_id is not None:
        lines.append(f"Telegram ID клиента: {record.redeemed_by_telegram_user_id}")
    if record.revoked_at is not None:
        lines.append(f"Отозван: {record.revoked_at.astimezone(UTC):%d.%m.%Y %H:%M UTC}")
    lines.append("Исходный код не хранится и повторно не показывается.")
    return "\n".join(lines)


def history_keyboard(page: AccessCodePage, offset: int) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text=f"#{item.id.hex[:8].upper()} · {format_code_status(item)}",
                callback_data=f"admin:codes:open:{item.id}",
            )
        ]
        for item in page.items
    ]
    navigation = []
    if offset:
        navigation.append(
            InlineKeyboardButton(
                text="⬅️ Предыдущие",
                callback_data=f"admin:codes-page:{max(0, offset - PAGE_SIZE)}",
            )
        )
    if page.has_more and offset + PAGE_SIZE <= 100000:
        navigation.append(
            InlineKeyboardButton(
                text="Следующие ➡️",
                callback_data=f"admin:codes-page:{offset + PAGE_SIZE}",
            )
        )
    if navigation:
        rows.append(navigation)
    rows.extend(back_keyboard().inline_keyboard)
    return InlineKeyboardMarkup(inline_keyboard=rows)


def register_admin_code_handlers(router: Router, api_client: ApiGatewayClient) -> None:
    async def show_history(callback: CallbackQuery, offset: int) -> None:
        try:
            page = await api_client.list_access_codes(offset=offset, limit=PAGE_SIZE)
        except ApiGatewayAuthenticationError:
            await callback.answer("Ошибка авторизации API", show_alert=True)
            return
        except (ApiGatewayUnavailableError, ApiGatewayResponseError):
            await callback.answer("История кодов временно недоступна", show_alert=True)
            return
        await callback.answer()
        if callback.message is not None:
            await callback.message.edit_text(
                "<b>История кодов</b>\nВыберите запись."
                if page.items
                else "<b>История кодов</b>\nКодов пока нет.",
                parse_mode=ParseMode.HTML,
                reply_markup=history_keyboard(page, offset),
            )

    @router.callback_query(F.data == "admin:codes-history")
    async def open_history(callback: CallbackQuery) -> None:
        await show_history(callback, 0)

    @router.callback_query(F.data.startswith("admin:codes-page:"))
    async def open_history_page(callback: CallbackQuery) -> None:
        raw_offset = (callback.data or "").removeprefix("admin:codes-page:")
        if not raw_offset.isdecimal():
            await callback.answer("Некорректная страница", show_alert=True)
            return
        offset = int(raw_offset)
        if offset > 100000 or offset % PAGE_SIZE:
            await callback.answer("Некорректная страница", show_alert=True)
            return
        await show_history(callback, offset)

    @router.callback_query(F.data.startswith("admin:codes:open:"))
    async def open_code_record(callback: CallbackQuery) -> None:
        raw_id = (callback.data or "").removeprefix("admin:codes:open:")
        try:
            code_id = UUID(raw_id)
        except ValueError:
            await callback.answer("Некорректный ID кода", show_alert=True)
            return
        try:
            record = await api_client.find_access_code(str(code_id))
        except ApiGatewayAuthenticationError:
            await callback.answer("Ошибка авторизации API", show_alert=True)
            return
        except (ApiGatewayUnavailableError, ApiGatewayResponseError):
            await callback.answer("Код временно недоступен", show_alert=True)
            return
        if record is None:
            await callback.answer("Код не найден", show_alert=True)
            return
        await callback.answer()
        if callback.message is not None:
            await callback.message.edit_text(
                format_code_record(record),
                parse_mode=ParseMode.HTML,
                reply_markup=InlineKeyboardMarkup(
                    inline_keyboard=[
                        [
                            InlineKeyboardButton(
                                text="⬅️ К истории", callback_data="admin:codes-history"
                            )
                        ],
                        *back_keyboard().inline_keyboard,
                    ]
                ),
            )

    @router.callback_query(F.data == "admin:codes-search")
    async def request_code_query(callback: CallbackQuery, state: FSMContext) -> None:
        await state.clear()
        await state.set_state(SearchAccessCode.query)
        await callback.answer()
        if callback.message is not None:
            await callback.message.edit_text(
                "<b>Поиск кода</b>\nОтправьте код доступа или ID записи.",
                parse_mode=ParseMode.HTML,
                reply_markup=InlineKeyboardMarkup(
                    inline_keyboard=[
                        [
                            InlineKeyboardButton(
                                text="✖️ Отменить",
                                callback_data="admin:codes-search-cancel",
                            )
                        ]
                    ]
                ),
            )

    @router.callback_query(F.data == "admin:codes-search-cancel")
    async def cancel_code_search(callback: CallbackQuery, state: FSMContext) -> None:
        await state.clear()
        await callback.answer()
        if callback.message is not None:
            await callback.message.edit_text(
                "<b>Коды доступа</b>\nУправление доступом клиентов.",
                parse_mode=ParseMode.HTML,
                reply_markup=codes_menu_keyboard(),
            )

    @router.message(SearchAccessCode.query, F.text)
    async def search_code(message: Message, state: FSMContext) -> None:
        query = (message.text or "").strip()
        if not query or len(query) > 64:
            await message.answer("Введите код доступа или ID записи (до 64 символов).")
            return
        try:
            await message.delete()
        except TelegramAPIError:
            pass
        try:
            record = await api_client.find_access_code(query)
        except ApiGatewayAuthenticationError:
            await message.answer("Ошибка авторизации API.")
            return
        except (ApiGatewayUnavailableError, ApiGatewayResponseError):
            await message.answer("Сервис кодов временно недоступен. Повторите позже.")
            return
        if record is None:
            await message.answer("Код не найден. Попробуйте ещё раз.")
            return
        await state.clear()
        await message.answer(
            format_code_record(record),
            parse_mode=ParseMode.HTML,
            reply_markup=back_keyboard(),
        )
