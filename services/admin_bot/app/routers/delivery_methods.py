import re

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
from app.states.admin_workflows import CreateDeliveryMethod

MAX_DELIVERY_DESCRIPTION_LENGTH = 5_000
_CODE_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_MONEY_PATTERN = re.compile(r"^\d+(?:[.,]\d{1,2})?$")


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
                    text="✅ Создать метод", callback_data="admin:delivery:confirm"
                )
            ],
            [InlineKeyboardButton(text="✖️ Отменить", callback_data="admin:delivery")],
        ]
    )


def build_delivery_list_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="➕ Создать метод", callback_data="admin:delivery-create"
                )
            ],
            [
                InlineKeyboardButton(
                    text="⬅️ К доставке", callback_data="admin:delivery"
                ),
                InlineKeyboardButton(
                    text="🏠 Главное меню", callback_data="admin:main"
                ),
            ],
        ]
    )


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
    if not _MONEY_PATTERN.fullmatch(normalized_value):
        return None

    whole, separator, fractional = normalized_value.replace(",", ".").partition(".")
    return (
        int(whole) * 100 + int((fractional + "00")[:2])
        if separator
        else int(whole) * 100
    )


def format_delivery_draft(draft: dict[str, object]) -> str:
    description = draft.get("description") or "не указано"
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
    @router.callback_query(
        F.data.in_({"admin:delivery-list", "admin:delivery-archive"})
    )
    async def list_delivery_methods(callback: CallbackQuery) -> None:
        try:
            methods = await api_gateway_client.list_delivery_methods()
        except ApiGatewayAuthenticationError:
            await callback.answer("Ошибка авторизации API", show_alert=True)
            return
        except (ApiGatewayUnavailableError, ApiGatewayResponseError):
            await callback.answer(
                "Сервис доставки временно недоступен", show_alert=True
            )
            return

        is_archive = callback.data == "admin:delivery-archive"
        filtered_methods = (
            tuple(method for method in methods if not method.is_active)
            if is_archive
            else tuple(method for method in methods if method.is_active)
        )
        await callback.answer()
        if callback.message is not None:
            await callback.message.edit_text(
                format_delivery_methods(
                    "Архив способов доставки"
                    if is_archive
                    else "Активные способы доставки",
                    filtered_methods,
                ),
                parse_mode=ParseMode.HTML,
                reply_markup=build_delivery_list_keyboard(),
            )

    @router.callback_query(F.data == "admin:delivery-create")
    async def begin_delivery_creation(
        callback: CallbackQuery,
        state: FSMContext,
    ) -> None:
        await state.clear()
        await state.set_state(CreateDeliveryMethod.code)
        await callback.answer()
        if callback.message is not None:
            await callback.message.edit_text(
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
        await message.answer(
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
            await callback.message.edit_text(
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
        await message.answer(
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
            await callback.message.edit_text(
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
