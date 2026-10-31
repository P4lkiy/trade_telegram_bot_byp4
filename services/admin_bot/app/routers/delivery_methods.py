import re
from uuid import UUID

from aiogram import F, Router, html
from aiogram.enums import ParseMode
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from app.clients.api_gateway import (
    AdminDeliveryMethod,
    ApiGatewayAuthenticationError,
    ApiGatewayClient,
    ApiGatewayResponseError,
    ApiGatewayUnavailableError,
)
from app.states.admin_workflows import CreateDeliveryMethod, EditDeliveryMethod
from app.ui.rich_messages import edit_menu, send_menu

MAX_DELIVERY_DESCRIPTION_LENGTH = 5_000
DELIVERY_PAGE_SIZE = 10
EDITABLE_FIELDS = frozenset({"code", "title", "description", "price_amount"})
_CODE_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_MONEY_PATTERN = re.compile(r"^\d+(?:[.,]\d{1,2})?$")


def description_preview(value: str | None) -> str:
    description = value or "не указано"
    return description if len(description) <= 3_000 else description[:3_000] + "…"


def build_delivery_kind_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🏪 Самовывоз", callback_data="admin:delivery:kind:pickup"
                ),
                InlineKeyboardButton(
                    text="🚗 Курьер", callback_data="admin:delivery:kind:courier"
                ),
            ],
            [
                InlineKeyboardButton(
                    text="📮 Почта", callback_data="admin:delivery:kind:postal"
                )
            ],
            [InlineKeyboardButton(text="✖️ Отменить", callback_data="admin:delivery")],
        ]
    )


def build_delivery_confirmation_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ Создать метод",
                    callback_data="admin:delivery:confirm",
                    style="success",
                )
            ],
            [InlineKeyboardButton(text="✖️ Отменить", callback_data="admin:delivery")],
        ]
    )


def build_delivery_list_keyboard(
    methods: tuple[AdminDeliveryMethod, ...],
    *,
    active: bool,
    offset: int,
    has_more: bool,
) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text=f"{'✅' if method.is_active else '🗃️'} {method.title[:40]}",
                callback_data=f"ad:m:o:{method.id}",
            )
        ]
        for method in methods
    ]
    navigation = []
    flag = int(active)
    if offset:
        navigation.append(
            InlineKeyboardButton(
                text="⬅️ Назад",
                callback_data=f"ad:m:p:{flag}:{offset - DELIVERY_PAGE_SIZE}",
            )
        )
    if has_more:
        navigation.append(
            InlineKeyboardButton(
                text="Далее ➡️",
                callback_data=f"ad:m:p:{flag}:{offset + DELIVERY_PAGE_SIZE}",
            )
        )
    if navigation:
        rows.append(navigation)
    rows.extend(
        [
            [
                InlineKeyboardButton(
                    text="➕ Создать метод", callback_data="admin:delivery-create"
                )
            ],
            [InlineKeyboardButton(text="⬅️ К доставке", callback_data="admin:delivery")],
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def format_delivery_method(method: AdminDeliveryMethod) -> str:
    return (
        f"<b>{html.quote(method.title)}</b>\n\n"
        f"Код: {html.code(method.code)}\n"
        f"Тип: {html.quote(method.kind)}\n"
        f"Описание: {html.quote(description_preview(method.description))}\n"
        f"Стоимость: {method.price_amount / 100:.2f} {html.quote(method.currency)}\n"
        f"Статус: {'активен' if method.is_active else 'в архиве'}"
    )


def build_delivery_method_keyboard(method: AdminDeliveryMethod) -> InlineKeyboardMarkup:
    method_id = method.id
    rows = [
        [
            InlineKeyboardButton(
                text="✏️ Название", callback_data=f"ad:m:e:title:{method_id}"
            ),
            InlineKeyboardButton(
                text="💶 Цена", callback_data=f"ad:m:e:price_amount:{method_id}"
            ),
        ],
        [
            InlineKeyboardButton(
                text="📝 Описание", callback_data=f"ad:m:e:description:{method_id}"
            ),
            InlineKeyboardButton(
                text="🔤 Код", callback_data=f"ad:m:e:code:{method_id}"
            ),
        ],
        [InlineKeyboardButton(text="🚚 Тип", callback_data=f"ad:m:kind:{method_id}")],
    ]
    if method.is_active:
        rows.append(
            [
                InlineKeyboardButton(
                    text="🗃️ В архив", callback_data=f"ad:m:archive:{method_id}"
                )
            ]
        )
    else:
        rows.append(
            [
                InlineKeyboardButton(
                    text="✅ Восстановить", callback_data=f"ad:m:restore:{method_id}"
                )
            ]
        )
    rows.append(
        [
            InlineKeyboardButton(
                text="⬅️ К списку",
                callback_data="admin:delivery-list"
                if method.is_active
                else "admin:delivery-archive",
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def parse_method_id(value: str | None, prefix: str) -> UUID | None:
    if value is None or not value.startswith(prefix):
        return None
    try:
        return UUID(value.removeprefix(prefix))
    except ValueError:
        return None


def format_delivery_methods(
    title: str,
    methods: tuple[AdminDeliveryMethod, ...],
) -> str:
    if not methods:
        return f"<b>{title}</b>\n\nНичего не найдено."

    lines = ["✅" if method.is_active else "🗃️" for method in methods]
    formatted_lines = [
        f"{state} {html.quote(method.title)} — {method.price_amount / 100:.2f} {html.quote(method.currency)}"
        for state, method in zip(lines, methods, strict=True)
    ]
    return f"<b>{title}</b>\n\n" + "\n".join(formatted_lines)


def parse_price_to_minor_units(value: str) -> int | None:
    normalized_value = value.strip()
    if len(normalized_value) > 13 or not _MONEY_PATTERN.fullmatch(normalized_value):
        return None

    whole, separator, fractional = normalized_value.replace(",", ".").partition(".")
    amount = (
        int(whole) * 100 + int((fractional + "00")[:2])
        if separator
        else int(whole) * 100
    )
    return amount if amount <= 2_147_483_647 else None


def format_delivery_draft(draft: dict[str, object]) -> str:
    description = description_preview(
        str(draft["description"]) if draft.get("description") is not None else None
    )
    price_amount = int(draft["price_amount"])
    return (
        "<b>Проверь способ доставки</b>\n\n"
        f"Код: {html.code(str(draft['code']))}\n"
        f"Тип: {html.quote(str(draft['kind']))}\n"
        f"Название: {html.quote(str(draft['title']))}\n"
        f"Описание: {html.quote(str(description))}\n"
        f"Стоимость: {price_amount / 100:.2f} EUR"
    )


def register_delivery_method_handlers(
    router: Router,
    api_gateway_client: ApiGatewayClient,
) -> None:
    async def show_method(callback: CallbackQuery, method_id: UUID) -> None:
        try:
            method = await api_gateway_client.get_delivery_method(method_id)
        except ApiGatewayAuthenticationError:
            await callback.answer("Ошибка авторизации API", show_alert=True)
            return
        except (ApiGatewayUnavailableError, ApiGatewayResponseError):
            await callback.answer("Способ доставки недоступен", show_alert=True)
            return
        await callback.answer()
        if callback.message is not None:
            await edit_menu(
                callback.message,
                format_delivery_method(method),
                parse_mode=ParseMode.HTML,
                reply_markup=build_delivery_method_keyboard(method),
            )

    async def show_method_page(
        callback: CallbackQuery, *, active: bool, offset: int
    ) -> None:
        try:
            page = await api_gateway_client.list_delivery_methods(
                limit=DELIVERY_PAGE_SIZE + 1, offset=offset, is_active=active
            )
        except ApiGatewayAuthenticationError:
            await callback.answer("Ошибка авторизации API", show_alert=True)
            return
        except (ApiGatewayUnavailableError, ApiGatewayResponseError):
            await callback.answer(
                "Сервис доставки временно недоступен", show_alert=True
            )
            return
        methods = page[:DELIVERY_PAGE_SIZE]
        await callback.answer()
        if callback.message is not None:
            await edit_menu(
                callback.message,
                format_delivery_methods(
                    "Активные способы доставки"
                    if active
                    else "Архив способов доставки",
                    methods,
                ),
                parse_mode=ParseMode.HTML,
                reply_markup=build_delivery_list_keyboard(
                    methods,
                    active=active,
                    offset=offset,
                    has_more=len(page) > DELIVERY_PAGE_SIZE,
                ),
            )

    @router.callback_query(
        F.data.in_({"admin:delivery-list", "admin:delivery-archive"})
    )
    async def list_delivery_methods(callback: CallbackQuery) -> None:
        await show_method_page(
            callback, active=callback.data == "admin:delivery-list", offset=0
        )

    @router.callback_query(F.data.startswith("ad:m:p:"))
    async def open_method_page(callback: CallbackQuery) -> None:
        parts = (callback.data or "").split(":")
        if len(parts) != 5 or parts[3] not in {"0", "1"} or not parts[4].isdecimal():
            await callback.answer("Некорректная страница", show_alert=True)
            return
        offset = int(parts[4])
        if offset > 10000 or offset % DELIVERY_PAGE_SIZE:
            await callback.answer("Некорректная страница", show_alert=True)
            return
        await show_method_page(callback, active=parts[3] == "1", offset=offset)

    @router.callback_query(F.data.startswith("ad:m:o:"))
    async def open_method(callback: CallbackQuery) -> None:
        method_id = parse_method_id(callback.data, "ad:m:o:")
        if method_id is None:
            await callback.answer("Некорректный метод", show_alert=True)
            return
        await show_method(callback, method_id)

    @router.callback_query(F.data.startswith("ad:m:e:"))
    async def begin_method_edit(callback: CallbackQuery, state: FSMContext) -> None:
        parts = (callback.data or "").split(":")
        if len(parts) != 5 or parts[3] not in EDITABLE_FIELDS:
            await callback.answer("Некорректное поле", show_alert=True)
            return
        method_id = parse_method_id(parts[4], "")
        if method_id is None:
            await callback.answer("Некорректный метод", show_alert=True)
            return
        try:
            await api_gateway_client.get_delivery_method(method_id)
        except (
            ApiGatewayAuthenticationError,
            ApiGatewayUnavailableError,
            ApiGatewayResponseError,
        ):
            await callback.answer("Способ доставки недоступен", show_alert=True)
            return
        await state.clear()
        await state.update_data(method_id=str(method_id), field=parts[3])
        await state.set_state(EditDeliveryMethod.value)
        hints = {
            "code": "Код: строчные латинские буквы, цифры и дефисы (до 64).",
            "title": "Название: от 1 до 128 символов.",
            "description": "Описание: до 5000 символов; '-' удалит описание.",
            "price_amount": "Цена в EUR: например 4.99 или 0.",
        }
        await callback.answer()
        if callback.message is not None:
            await edit_menu(
                callback.message,
                f"<b>Изменить способ доставки</b>\n{hints[parts[3]]}",
                parse_mode=ParseMode.HTML,
                reply_markup=InlineKeyboardMarkup(
                    inline_keyboard=[
                        [
                            InlineKeyboardButton(
                                text="✖️ Отменить", callback_data="ad:m:cancel"
                            )
                        ]
                    ]
                ),
            )

    @router.callback_query(EditDeliveryMethod.value, F.data == "ad:m:cancel")
    async def cancel_method_edit(callback: CallbackQuery, state: FSMContext) -> None:
        data = await state.get_data()
        await state.clear()
        method_id = parse_method_id(str(data.get("method_id", "")), "")
        if method_id is None:
            await callback.answer("Сценарий отменён")
            return
        await show_method(callback, method_id)

    @router.message(EditDeliveryMethod.value, F.text)
    async def save_method_edit(message: Message, state: FSMContext) -> None:
        data = await state.get_data()
        method_id = parse_method_id(str(data.get("method_id", "")), "")
        field = data.get("field")
        if method_id is None or field not in EDITABLE_FIELDS:
            await state.clear()
            await message.answer("Сценарий истёк. Откройте способ доставки заново.")
            return
        value = (message.text or "").strip()
        if field == "code":
            valid = len(value) <= 64 and bool(_CODE_PATTERN.fullmatch(value))
            converted: object = value
        elif field == "title":
            valid = 1 <= len(value) <= 128
            converted = value
        elif field == "description":
            valid = value == "-" or 1 <= len(value) <= MAX_DELIVERY_DESCRIPTION_LENGTH
            converted = None if value == "-" else value
        else:
            price = parse_price_to_minor_units(value)
            valid = price is not None
            converted = price
        if not valid:
            await message.answer(
                "Некорректное значение. Проверьте формат и повторите ввод."
            )
            return
        try:
            updated = await api_gateway_client.update_delivery_method(
                method_id, {field: converted}
            )
        except ApiGatewayAuthenticationError:
            await message.answer("Ошибка авторизации API")
            return
        except (ApiGatewayUnavailableError, ApiGatewayResponseError):
            await message.answer(
                "Не удалось сохранить. Проверьте уникальность кода и повторите ввод."
            )
            return
        await state.clear()
        await send_menu(
            message,
            "<b>Изменения сохранены</b>\n\n" + format_delivery_method(updated),
            parse_mode=ParseMode.HTML,
            reply_markup=build_delivery_method_keyboard(updated),
        )

    @router.callback_query(F.data.startswith("ad:m:kind:"))
    async def choose_method_kind(callback: CallbackQuery) -> None:
        method_id = parse_method_id(callback.data, "ad:m:kind:")
        if method_id is None:
            await callback.answer("Некорректный метод", show_alert=True)
            return
        await callback.answer()
        if callback.message is not None:
            await edit_menu(
                callback.message,
                "<b>Тип доставки</b>\nВыберите новый тип.",
                parse_mode=ParseMode.HTML,
                reply_markup=InlineKeyboardMarkup(
                    inline_keyboard=[
                        [
                            InlineKeyboardButton(
                                text="🏪 Самовывоз",
                                callback_data=f"ad:m:setkind:pickup:{method_id}",
                            )
                        ],
                        [
                            InlineKeyboardButton(
                                text="🚗 Курьер",
                                callback_data=f"ad:m:setkind:courier:{method_id}",
                            )
                        ],
                        [
                            InlineKeyboardButton(
                                text="📮 Почта",
                                callback_data=f"ad:m:setkind:postal:{method_id}",
                            )
                        ],
                        [
                            InlineKeyboardButton(
                                text="⬅️ Назад", callback_data=f"ad:m:o:{method_id}"
                            )
                        ],
                    ]
                ),
            )

    @router.callback_query(F.data.startswith("ad:m:setkind:"))
    async def set_method_kind(callback: CallbackQuery) -> None:
        parts = (callback.data or "").split(":")
        if len(parts) != 5 or parts[3] not in {"pickup", "courier", "postal"}:
            await callback.answer("Некорректный тип", show_alert=True)
            return
        method_id = parse_method_id(parts[4], "")
        if method_id is None:
            await callback.answer("Некорректный метод", show_alert=True)
            return
        try:
            await api_gateway_client.update_delivery_method(
                method_id, {"kind": parts[3]}
            )
        except (
            ApiGatewayAuthenticationError,
            ApiGatewayUnavailableError,
            ApiGatewayResponseError,
        ):
            await callback.answer("Не удалось изменить тип", show_alert=True)
            return
        await show_method(callback, method_id)

    @router.callback_query(F.data.startswith("ad:m:archive:"))
    async def request_method_archive(callback: CallbackQuery) -> None:
        method_id = parse_method_id(callback.data, "ad:m:archive:")
        if method_id is None:
            await callback.answer("Некорректный метод", show_alert=True)
            return
        await callback.answer()
        if callback.message is not None:
            await edit_menu(
                callback.message,
                "<b>Отправить способ доставки в архив?</b>\nНовые клиенты больше не смогут его выбрать.",
                parse_mode=ParseMode.HTML,
                reply_markup=InlineKeyboardMarkup(
                    inline_keyboard=[
                        [
                            InlineKeyboardButton(
                                text="🗃️ Подтвердить",
                                callback_data=f"ad:m:archiveyes:{method_id}",
                                style="danger",
                            )
                        ],
                        [
                            InlineKeyboardButton(
                                text="⬅️ Назад", callback_data=f"ad:m:o:{method_id}"
                            )
                        ],
                    ]
                ),
            )

    @router.callback_query(F.data.startswith("ad:m:archiveyes:"))
    async def confirm_method_archive(callback: CallbackQuery) -> None:
        method_id = parse_method_id(callback.data, "ad:m:archiveyes:")
        if method_id is None:
            await callback.answer("Некорректный метод", show_alert=True)
            return
        try:
            await api_gateway_client.archive_delivery_method(method_id)
        except (
            ApiGatewayAuthenticationError,
            ApiGatewayUnavailableError,
            ApiGatewayResponseError,
        ):
            await callback.answer("Не удалось архивировать метод", show_alert=True)
            return
        await show_method(callback, method_id)

    @router.callback_query(F.data.startswith("ad:m:restore:"))
    async def restore_method(callback: CallbackQuery) -> None:
        method_id = parse_method_id(callback.data, "ad:m:restore:")
        if method_id is None:
            await callback.answer("Некорректный метод", show_alert=True)
            return
        try:
            await api_gateway_client.update_delivery_method(
                method_id, {"is_active": True}
            )
        except (
            ApiGatewayAuthenticationError,
            ApiGatewayUnavailableError,
            ApiGatewayResponseError,
        ):
            await callback.answer("Не удалось восстановить метод", show_alert=True)
            return
        await show_method(callback, method_id)

    @router.callback_query(F.data == "admin:delivery-create")
    async def begin_delivery_creation(
        callback: CallbackQuery,
        state: FSMContext,
    ) -> None:
        await state.clear()
        await state.set_state(CreateDeliveryMethod.code)
        await callback.answer()
        if callback.message is not None:
            await edit_menu(
                callback.message,
                "<b>Код доставки</b>\nНапример: <code>berlin-courier</code>. Только строчные латинские буквы, цифры и дефисы.",
                parse_mode=ParseMode.HTML,
                reply_markup=InlineKeyboardMarkup(
                    inline_keyboard=[
                        [
                            InlineKeyboardButton(
                                text="✖️ Отменить", callback_data="admin:delivery"
                            )
                        ]
                    ]
                ),
            )

    @router.message(CreateDeliveryMethod.code, F.text)
    async def receive_delivery_code(message: Message, state: FSMContext) -> None:
        code = (message.text or "").strip().lower()
        if len(code) > 64 or not _CODE_PATTERN.fullmatch(code):
            await message.answer(
                "Код должен содержать до 64 символов: a-z, цифры и дефисы."
            )
            return

        await state.update_data(code=code)
        await state.set_state(CreateDeliveryMethod.kind)
        await send_menu(
            message,
            "<b>Тип доставки</b>",
            parse_mode=ParseMode.HTML,
            reply_markup=build_delivery_kind_keyboard(),
        )

    @router.callback_query(
        CreateDeliveryMethod.kind, F.data.startswith("admin:delivery:kind:")
    )
    async def receive_delivery_kind(callback: CallbackQuery, state: FSMContext) -> None:
        kind = (
            callback.data.removeprefix("admin:delivery:kind:") if callback.data else ""
        )
        if kind not in {"pickup", "courier", "postal"}:
            await callback.answer("Некорректный тип", show_alert=True)
            return

        await state.update_data(kind=kind)
        await state.set_state(CreateDeliveryMethod.title)
        await callback.answer()
        if callback.message is not None:
            await edit_menu(
                callback.message,
                "<b>Название</b>\nНапример: Курьер по Берлину.",
                parse_mode=ParseMode.HTML,
                reply_markup=InlineKeyboardMarkup(
                    inline_keyboard=[
                        [
                            InlineKeyboardButton(
                                text="✖️ Отменить", callback_data="admin:delivery"
                            )
                        ]
                    ]
                ),
            )

    @router.message(CreateDeliveryMethod.title, F.text)
    async def receive_delivery_title(message: Message, state: FSMContext) -> None:
        title = (message.text or "").strip()
        if not title or len(title) > 128:
            await message.answer("Название должно содержать от 1 до 128 символов.")
            return

        await state.update_data(title=title)
        await state.set_state(CreateDeliveryMethod.description)
        await message.answer(
            "<b>Описание</b>\nОтправь текст или <code>-</code>, чтобы оставить пустым.",
            parse_mode=ParseMode.HTML,
        )

    @router.message(CreateDeliveryMethod.description, F.text)
    async def receive_delivery_description(message: Message, state: FSMContext) -> None:
        description = (message.text or "").strip()
        if description == "-":
            description = None
        elif not description or len(description) > MAX_DELIVERY_DESCRIPTION_LENGTH:
            await message.answer(
                "Описание должно быть до 5 000 символов или знаком <code>-</code>.",
                parse_mode=ParseMode.HTML,
            )
            return

        await state.update_data(description=description)
        await state.set_state(CreateDeliveryMethod.price)
        await message.answer(
            "<b>Стоимость</b>\nВведи сумму в EUR, например <code>4.99</code>. Для бесплатной доставки — <code>0</code>.",
            parse_mode=ParseMode.HTML,
        )

    @router.message(CreateDeliveryMethod.price, F.text)
    async def receive_delivery_price(message: Message, state: FSMContext) -> None:
        price_amount = parse_price_to_minor_units(message.text or "")
        if price_amount is None:
            await message.answer(
                "Укажи сумму в формате <code>4.99</code> или <code>0</code>.",
                parse_mode=ParseMode.HTML,
            )
            return

        await state.update_data(price_amount=price_amount)
        draft = await state.get_data()
        await state.set_state(CreateDeliveryMethod.confirmation)
        await send_menu(
            message,
            format_delivery_draft(draft),
            parse_mode=ParseMode.HTML,
            reply_markup=build_delivery_confirmation_keyboard(),
        )

    @router.callback_query(
        CreateDeliveryMethod.confirmation, F.data == "admin:delivery:confirm"
    )
    async def confirm_delivery_method(
        callback: CallbackQuery, state: FSMContext
    ) -> None:
        draft = await state.get_data()
        try:
            created = await api_gateway_client.create_delivery_method(
                code=str(draft["code"]),
                kind=str(draft["kind"]),
                title=str(draft["title"]),
                description=(
                    str(draft["description"])
                    if draft.get("description") is not None
                    else None
                ),
                price_amount=int(draft["price_amount"]),
            )
        except (KeyError, TypeError, ValueError):
            await state.clear()
            await callback.answer("Черновик повреждён", show_alert=True)
            return
        except ApiGatewayAuthenticationError:
            await callback.answer("Ошибка авторизации API", show_alert=True)
            return
        except (ApiGatewayUnavailableError, ApiGatewayResponseError):
            await callback.answer("Не удалось создать способ доставки", show_alert=True)
            return

        await state.clear()
        await callback.answer("Способ доставки создан")
        if callback.message is not None:
            await edit_menu(
                callback.message,
                "<b>Способ доставки создан</b>\n\n"
                f"{html.quote(created.title)}\n"
                f"Код: {html.code(created.code)}\n"
                f"Стоимость: {created.price_amount / 100:.2f} {html.quote(created.currency)}",
                parse_mode=ParseMode.HTML,
                reply_markup=InlineKeyboardMarkup(
                    inline_keyboard=[
                        [
                            InlineKeyboardButton(
                                text="🚚 К доставке", callback_data="admin:delivery"
                            ),
                            InlineKeyboardButton(
                                text="🏠 Главное меню", callback_data="admin:main"
                            ),
                        ]
                    ]
                ),
            )
