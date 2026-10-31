import re
from uuid import UUID, uuid4

from aiogram import Bot, F, Router, html
from aiogram.enums import ParseMode
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from app.clients.api_gateway import (
    AdminProductVariantSummary,
    ApiGatewayAuthenticationError,
    ApiGatewayClient,
    ApiGatewayResponseError,
    ApiGatewayUnavailableError,
)
from app.clients.media_service import (
    MediaServiceAuthenticationError,
    MediaServiceClient,
    MediaServiceDeleteError,
    MediaServiceUnavailableError,
    MediaServiceUploadError,
)
from app.routers.product_variants import (
    MAX_SKU_LENGTH,
    MAX_STOCK_QUANTITY,
    MAX_TITLE_LENGTH,
    build_admin_actor,
    parse_money_to_minor_units,
    parse_stock_quantity,
)
from app.states.admin_workflows import EditProductVariant
from app.ui.rich_messages import edit_menu, send_menu

MAX_STOCK_REASON_LENGTH = 256
SKU_PATTERN = re.compile(r"^[A-Z0-9][A-Z0-9_-]{0,63}$")


def parse_variant_id(value: str | None) -> UUID | None:
    try:
        return UUID(value or "")
    except ValueError:
        return None


def build_variant_keyboard(variant: AdminProductVariantSummary) -> InlineKeyboardMarkup:
    active_label = "⏸️ Скрыть вариант" if variant.is_active else "▶️ Вернуть вариант"
    active_action = "x" if variant.is_active else "a"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✏️ Название", callback_data=f"admin:v:t:{variant.id}"
                ),
                InlineKeyboardButton(
                    text="🏷️ SKU", callback_data=f"admin:v:s:{variant.id}"
                ),
            ],
            [
                InlineKeyboardButton(
                    text="💶 Цена", callback_data=f"admin:v:p:{variant.id}"
                ),
                InlineKeyboardButton(
                    text="📊 Себестоимость", callback_data=f"admin:v:c:{variant.id}"
                ),
            ],
            [
                InlineKeyboardButton(
                    text="📦 Остаток", callback_data=f"admin:v:q:{variant.id}"
                )
            ],
            [
                InlineKeyboardButton(
                    text=f"🖼️ Фотографии ({len(variant.images)})",
                    callback_data=f"admin:v:m:{variant.id}",
                )
            ],
            [
                InlineKeyboardButton(
                    text=active_label,
                    callback_data=f"admin:v:{active_action}:{variant.id}",
                )
            ],
            [
                InlineKeyboardButton(
                    text="🗃️ Архивировать вариант",
                    callback_data=f"admin:v:r:{variant.id}",
                )
            ],
            [
                InlineKeyboardButton(
                    text="⬅️ К товару", callback_data=f"admin:p:o:{variant.product_id}"
                ),
                InlineKeyboardButton(
                    text="🏠 Главное меню", callback_data="admin:main"
                ),
            ],
        ]
    )


def build_variant_cancel_keyboard(variant_id: UUID) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✖️ Отменить", callback_data=f"admin:v:z:{variant_id}"
                )
            ]
        ]
    )


def build_variant_archive_keyboard(
    variant: AdminProductVariantSummary,
) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🗃️ Да, архивировать",
                    callback_data=f"admin:v:rc:{variant.id}",
                    style="danger",
                )
            ],
            [
                InlineKeyboardButton(
                    text="⬅️ Назад к варианту",
                    callback_data=f"admin:v:o:{variant.id}",
                )
            ],
        ]
    )


def build_photo_manager_keyboard(
    variant: AdminProductVariantSummary,
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = [
        [
            InlineKeyboardButton(
                text="➕ Добавить фотографию",
                callback_data=f"admin:v:g:{variant.id}",
            )
        ]
    ]
    for position, image in enumerate(variant.images, start=1):
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"♻️ Заменить {position}",
                    callback_data=f"admin:i:r:{image.id}",
                ),
                InlineKeyboardButton(
                    text=f"↕️ Позиция {position}",
                    callback_data=f"admin:i:m:{image.id}",
                ),
            ]
        )
        if len(variant.images) > 1:
            rows.append(
                [
                    InlineKeyboardButton(
                        text=f"🗑️ Удалить {position}",
                        callback_data=f"admin:i:d:{image.id}",
                    )
                ]
            )
    rows.append(
        [
            InlineKeyboardButton(
                text="⬅️ К варианту", callback_data=f"admin:v:o:{variant.id}"
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def build_photo_delete_confirmation_keyboard(image_id: UUID) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🗑️ Да, удалить",
                    callback_data=f"admin:i:dc:{image_id}",
                    style="danger",
                )
            ],
            [InlineKeyboardButton(text="✖️ Отменить", callback_data="admin:i:cancel")],
        ]
    )


def format_variant_details(variant: AdminProductVariantSummary) -> str:
    status = "активен" if variant.is_active else "скрыт"
    return (
        f"<b>{html.quote(variant.title)}</b>\n\n"
        f"Статус: {status}\n"
        f"SKU: {html.code(variant.sku)}\n"
        f"Цена: {variant.price_amount / 100:.2f} {html.quote(variant.currency)}\n"
        f"Себестоимость: {variant.cost_amount / 100:.2f} {html.quote(variant.currency)}\n"
        f"Остаток: {variant.stock_quantity}\n"
        f"В резерве: {variant.reserved_quantity}\n"
        f"Доступно: {variant.available_quantity}\n"
        f"Фотографий: {len(variant.images)}"
    )


def format_photo_manager(variant: AdminProductVariantSummary) -> str:
    photos = "\n".join(
        f"{position}. {html.code(str(image.id)[:8])}"
        for position, image in enumerate(variant.images, start=1)
    )
    return (
        f"<b>Фотографии: {html.quote(variant.title)}</b>\n\n"
        f"{photos}\n\n"
        "Добавляй, заменяй, меняй порядок или удаляй фотографии."
    )


async def get_variant_or_show_error(
    callback: CallbackQuery,
    api_gateway_client: ApiGatewayClient,
    variant_id: UUID,
) -> AdminProductVariantSummary | None:
    try:
        return await api_gateway_client.get_product_variant(variant_id)
    except ApiGatewayAuthenticationError:
        await callback.answer("Ошибка авторизации API", show_alert=True)
    except (ApiGatewayUnavailableError, ApiGatewayResponseError):
        await callback.answer("Вариант временно недоступен", show_alert=True)
    return None


async def show_variant_details(
    callback: CallbackQuery,
    api_gateway_client: ApiGatewayClient,
    variant_id: UUID,
) -> None:
    variant = await get_variant_or_show_error(callback, api_gateway_client, variant_id)
    if variant is None:
        return

    await callback.answer()
    if callback.message is not None:
        await edit_menu(
            callback.message,
            format_variant_details(variant),
            parse_mode=ParseMode.HTML,
            reply_markup=build_variant_keyboard(variant),
        )


async def send_variant_details(
    message: Message,
    api_gateway_client: ApiGatewayClient,
    variant_id: UUID,
) -> None:
    try:
        variant = await api_gateway_client.get_product_variant(variant_id)
    except ApiGatewayAuthenticationError:
        await message.answer("Ошибка авторизации API.")
        return
    except (ApiGatewayUnavailableError, ApiGatewayResponseError):
        await message.answer("Изменение сохранено, но карточка временно недоступна.")
        return

    await send_menu(
        message,
        format_variant_details(variant),
        parse_mode=ParseMode.HTML,
        reply_markup=build_variant_keyboard(variant),
    )


async def show_photo_manager(
    callback: CallbackQuery,
    state: FSMContext,
    api_gateway_client: ApiGatewayClient,
    variant_id: UUID,
) -> None:
    variant = await get_variant_or_show_error(callback, api_gateway_client, variant_id)
    if variant is None:
        return
    await state.clear()
    await state.update_data(variant_id=str(variant.id))
    await callback.answer()
    if callback.message is not None:
        await edit_menu(
            callback.message,
            format_photo_manager(variant),
            parse_mode=ParseMode.HTML,
            reply_markup=build_photo_manager_keyboard(variant),
        )


async def send_photo_manager(
    message: Message,
    state: FSMContext,
    api_gateway_client: ApiGatewayClient,
    variant_id: UUID,
) -> None:
    try:
        variant = await api_gateway_client.get_product_variant(variant_id)
    except ApiGatewayAuthenticationError:
        await message.answer("Ошибка авторизации API.")
        return
    except (ApiGatewayUnavailableError, ApiGatewayResponseError):
        await message.answer("Фотографии временно недоступны.")
        return
    await state.clear()
    await state.update_data(variant_id=str(variant.id))
    await send_menu(
        message,
        format_photo_manager(variant),
        parse_mode=ParseMode.HTML,
        reply_markup=build_photo_manager_keyboard(variant),
    )


async def update_variant_from_callback(
    callback: CallbackQuery,
    api_gateway_client: ApiGatewayClient,
    variant_id: UUID,
    **fields: object,
) -> None:
    if callback.from_user is None:
        await callback.answer("Не удалось определить администратора", show_alert=True)
        return
    try:
        await api_gateway_client.update_product_variant(
            variant_id,
            admin=build_admin_actor(callback.from_user),
            **fields,
        )
    except ApiGatewayAuthenticationError:
        await callback.answer("Ошибка авторизации API", show_alert=True)
        return
    except (ApiGatewayUnavailableError, ApiGatewayResponseError, ValueError):
        await callback.answer("Не удалось обновить вариант", show_alert=True)
        return

    await show_variant_details(callback, api_gateway_client, variant_id)


def register_product_variant_management_handlers(
    router: Router,
    api_gateway_client: ApiGatewayClient,
    media_service_client: MediaServiceClient,
    max_image_bytes: int,
) -> None:
    @router.callback_query(F.data.startswith("admin:v:o:"))
    async def open_variant(callback: CallbackQuery) -> None:
        variant_id = parse_variant_id((callback.data or "").removeprefix("admin:v:o:"))
        if variant_id is None:
            await callback.answer("Некорректный вариант", show_alert=True)
            return
        await show_variant_details(callback, api_gateway_client, variant_id)

    @router.callback_query(F.data.startswith("admin:v:m:"))
    async def open_photo_manager(
        callback: CallbackQuery,
        state: FSMContext,
    ) -> None:
        variant_id = parse_variant_id((callback.data or "").removeprefix("admin:v:m:"))
        if variant_id is None:
            await callback.answer("Некорректный вариант", show_alert=True)
            return
        await show_photo_manager(callback, state, api_gateway_client, variant_id)

    @router.callback_query(F.data.startswith("admin:v:g:"))
    async def begin_add_variant_photo(
        callback: CallbackQuery,
        state: FSMContext,
    ) -> None:
        variant_id = parse_variant_id((callback.data or "").removeprefix("admin:v:g:"))
        if variant_id is None:
            await callback.answer("Некорректный вариант", show_alert=True)
            return
        await state.clear()
        await state.update_data(variant_id=str(variant_id))
        await state.set_state(EditProductVariant.photo)
        await callback.answer()
        if callback.message is not None:
            await edit_menu(
                callback.message,
                "<b>Добавить фотографию</b>\nОтправь обычную фотографию Telegram.",
                parse_mode=ParseMode.HTML,
                reply_markup=build_variant_cancel_keyboard(variant_id),
            )

    @router.callback_query(F.data.startswith("admin:i:r:"))
    async def begin_replace_variant_photo(
        callback: CallbackQuery,
        state: FSMContext,
    ) -> None:
        image_id = parse_variant_id((callback.data or "").removeprefix("admin:i:r:"))
        variant_id = parse_variant_id(
            str((await state.get_data()).get("variant_id", ""))
        )
        if image_id is None or variant_id is None:
            await callback.answer("Открой список фотографий заново", show_alert=True)
            return
        await state.update_data(image_id=str(image_id))
        await state.set_state(EditProductVariant.replace_photo)
        await callback.answer()
        if callback.message is not None:
            await edit_menu(
                callback.message,
                "<b>Заменить фотографию</b>\nОтправь новую обычную фотографию Telegram.",
                parse_mode=ParseMode.HTML,
                reply_markup=build_variant_cancel_keyboard(variant_id),
            )

    @router.callback_query(F.data.startswith("admin:i:m:"))
    async def begin_move_variant_photo(
        callback: CallbackQuery,
        state: FSMContext,
    ) -> None:
        image_id = parse_variant_id((callback.data or "").removeprefix("admin:i:m:"))
        variant_id = parse_variant_id(
            str((await state.get_data()).get("variant_id", ""))
        )
        if image_id is None or variant_id is None:
            await callback.answer("Открой список фотографий заново", show_alert=True)
            return
        await state.update_data(image_id=str(image_id))
        await state.set_state(EditProductVariant.image_position)
        await callback.answer()
        if callback.message is not None:
            await edit_menu(
                callback.message,
                "<b>Новая позиция</b>\nВведи номер фотографии: 1 будет первой.",
                parse_mode=ParseMode.HTML,
                reply_markup=build_variant_cancel_keyboard(variant_id),
            )

    @router.callback_query(F.data.startswith("admin:i:d:"))
    async def request_delete_variant_photo(
        callback: CallbackQuery,
        state: FSMContext,
    ) -> None:
        image_id = parse_variant_id((callback.data or "").removeprefix("admin:i:d:"))
        variant_id = parse_variant_id(
            str((await state.get_data()).get("variant_id", ""))
        )
        if image_id is None or variant_id is None:
            await callback.answer("Открой список фотографий заново", show_alert=True)
            return
        await callback.answer()
        if callback.message is not None:
            await edit_menu(
                callback.message,
                "<b>Удалить фотографию?</b>\nЭто нельзя отменить.",
                parse_mode=ParseMode.HTML,
                reply_markup=build_photo_delete_confirmation_keyboard(image_id),
            )

    @router.callback_query(F.data == "admin:i:cancel")
    async def cancel_delete_variant_photo(
        callback: CallbackQuery,
        state: FSMContext,
    ) -> None:
        variant_id = parse_variant_id(
            str((await state.get_data()).get("variant_id", ""))
        )
        if variant_id is None:
            await callback.answer("Открой список фотографий заново", show_alert=True)
            return
        await show_photo_manager(callback, state, api_gateway_client, variant_id)

    @router.callback_query(F.data.startswith("admin:i:dc:"))
    async def confirm_delete_variant_photo(
        callback: CallbackQuery,
        state: FSMContext,
    ) -> None:
        image_id = parse_variant_id((callback.data or "").removeprefix("admin:i:dc:"))
        variant_id = parse_variant_id(
            str((await state.get_data()).get("variant_id", ""))
        )
        if image_id is None or variant_id is None:
            await callback.answer("Открой список фотографий заново", show_alert=True)
            return
        try:
            variant = await api_gateway_client.get_product_variant(variant_id)
        except (
            ApiGatewayAuthenticationError,
            ApiGatewayUnavailableError,
            ApiGatewayResponseError,
        ):
            await callback.answer("Не удалось проверить фотографию", show_alert=True)
            return
        image = next((item for item in variant.images if item.id == image_id), None)
        if image is None:
            await callback.answer("Фотография больше не существует", show_alert=True)
            return
        try:
            await api_gateway_client.delete_product_variant_image(image_id)
        except ApiGatewayAuthenticationError:
            await callback.answer("Ошибка авторизации API", show_alert=True)
            return
        except (ApiGatewayUnavailableError, ApiGatewayResponseError):
            await callback.answer("Не удалось удалить фотографию", show_alert=True)
            return
        try:
            await media_service_client.delete_image(image_url=image.image_url)
        except (
            MediaServiceAuthenticationError,
            MediaServiceDeleteError,
            MediaServiceUnavailableError,
        ):
            await callback.answer(
                "Фото удалено из каталога, но старый файл пока остался в хранилище",
                show_alert=True,
            )
            return
        await show_photo_manager(callback, state, api_gateway_client, variant_id)

    @router.callback_query(F.data.regexp(r"^admin:v:[tspcq]:[0-9a-f-]{36}$"))
    async def begin_variant_edit(
        callback: CallbackQuery,
        state: FSMContext,
    ) -> None:
        parts = (callback.data or "").split(":")
        action, raw_variant_id = parts[2], parts[3]
        variant_id = parse_variant_id(raw_variant_id)
        if variant_id is None:
            await callback.answer("Некорректный вариант", show_alert=True)
            return

        prompts = {
            "t": (EditProductVariant.title, "<b>Новое название</b>\nДо 256 символов."),
            "s": (
                EditProductVariant.sku,
                "<b>Новый SKU</b>\nЛатинские буквы, цифры, <code>-</code> или <code>_</code>.",
            ),
            "p": (
                EditProductVariant.price,
                "<b>Новая цена</b>\nСумма в EUR, например <code>19.99</code>.",
            ),
            "c": (
                EditProductVariant.cost,
                "<b>Новая себестоимость</b>\nСумма в EUR, например <code>8.50</code>.",
            ),
            "q": (
                EditProductVariant.stock,
                "<b>Новый остаток</b>\nЦелое число от 0 до 1 000 000.",
            ),
        }
        target_state, prompt = prompts[action]
        await state.clear()
        await state.update_data(variant_id=str(variant_id))
        await state.set_state(target_state)
        await callback.answer()
        if callback.message is not None:
            await edit_menu(
                callback.message,
                prompt,
                parse_mode=ParseMode.HTML,
                reply_markup=build_variant_cancel_keyboard(variant_id),
            )

    @router.message(EditProductVariant.title, F.text)
    async def save_variant_title(message: Message, state: FSMContext) -> None:
        title = (message.text or "").strip()
        if not title or len(title) > MAX_TITLE_LENGTH:
            await message.answer("Название должно содержать от 1 до 256 символов.")
            return
        await save_variant_update(message, state, api_gateway_client, title=title)

    @router.message(EditProductVariant.sku, F.text)
    async def save_variant_sku(message: Message, state: FSMContext) -> None:
        sku = (message.text or "").strip().upper()
        if len(sku) > MAX_SKU_LENGTH or not SKU_PATTERN.fullmatch(sku):
            await message.answer(
                "SKU должен содержать 1-64 символа: A-Z, 0-9, - или _."
            )
            return
        await save_variant_update(message, state, api_gateway_client, sku=sku)

    @router.message(EditProductVariant.price, F.text)
    async def save_variant_price(message: Message, state: FSMContext) -> None:
        price_amount = parse_money_to_minor_units(message.text or "", allow_zero=False)
        if price_amount is None:
            await message.answer(
                "Укажи цену больше нуля, например <code>19.99</code>.",
                parse_mode=ParseMode.HTML,
            )
            return
        await save_variant_update(
            message,
            state,
            api_gateway_client,
            price_amount=price_amount,
        )

    @router.message(EditProductVariant.cost, F.text)
    async def save_variant_cost(message: Message, state: FSMContext) -> None:
        cost_amount = parse_money_to_minor_units(message.text or "", allow_zero=True)
        if cost_amount is None:
            await message.answer(
                "Укажи себестоимость, например <code>8.50</code>.",
                parse_mode=ParseMode.HTML,
            )
            return
        await save_variant_update(
            message,
            state,
            api_gateway_client,
            cost_amount=cost_amount,
        )

    @router.message(EditProductVariant.stock, F.text)
    async def receive_variant_stock(message: Message, state: FSMContext) -> None:
        stock_quantity = parse_stock_quantity(message.text or "")
        if stock_quantity is None:
            await message.answer(f"Укажи целое число от 0 до {MAX_STOCK_QUANTITY}.")
            return
        await state.update_data(stock_quantity=stock_quantity)
        await state.set_state(EditProductVariant.stock_reason)
        await message.answer(
            "<b>Причина изменения остатка</b>\n"
            "Например: <code>Поставка 12 шт.</code>. До 256 символов.",
            parse_mode=ParseMode.HTML,
        )

    @router.message(EditProductVariant.stock_reason, F.text)
    async def save_variant_stock(message: Message, state: FSMContext) -> None:
        reason = (message.text or "").strip()
        draft = await state.get_data()
        stock_quantity = draft.get("stock_quantity")
        if not reason or len(reason) > MAX_STOCK_REASON_LENGTH:
            await message.answer("Причина должна содержать от 1 до 256 символов.")
            return
        if not isinstance(stock_quantity, int):
            await state.clear()
            await message.answer("Черновик изменения потерян. Открой вариант снова.")
            return
        await save_variant_update(
            message,
            state,
            api_gateway_client,
            stock_quantity=stock_quantity,
            stock_adjustment_reason=reason,
        )

    @router.message(EditProductVariant.photo, F.photo)
    async def save_new_variant_photo(
        message: Message,
        state: FSMContext,
        bot: Bot,
    ) -> None:
        await upload_variant_photo(
            message,
            state,
            bot,
            api_gateway_client,
            media_service_client,
            max_image_bytes=max_image_bytes,
            replace=False,
        )

    @router.message(EditProductVariant.replace_photo, F.photo)
    async def replace_variant_photo(
        message: Message,
        state: FSMContext,
        bot: Bot,
    ) -> None:
        await upload_variant_photo(
            message,
            state,
            bot,
            api_gateway_client,
            media_service_client,
            max_image_bytes=max_image_bytes,
            replace=True,
        )

    @router.message(EditProductVariant.image_position, F.text)
    async def move_variant_photo(message: Message, state: FSMContext) -> None:
        raw_position = (message.text or "").strip()
        image_id = parse_variant_id(str((await state.get_data()).get("image_id", "")))
        variant_id = parse_variant_id(
            str((await state.get_data()).get("variant_id", ""))
        )
        if image_id is None or variant_id is None:
            await state.clear()
            await message.answer("Черновик изменения потерян. Открой фотографии снова.")
            return
        if not raw_position.isdecimal() or int(raw_position) < 1:
            await message.answer("Укажи номер позиции: 1, 2, 3 и так далее.")
            return
        try:
            await api_gateway_client.move_product_variant_image(
                image_id,
                position=int(raw_position) - 1,
            )
        except ApiGatewayAuthenticationError:
            await message.answer("Ошибка авторизации API.")
            return
        except (ApiGatewayUnavailableError, ApiGatewayResponseError):
            await message.answer("Не удалось изменить позицию фотографии.")
            return
        await send_photo_manager(message, state, api_gateway_client, variant_id)

    @router.callback_query(F.data.startswith("admin:v:z:"))
    async def cancel_variant_edit(
        callback: CallbackQuery,
        state: FSMContext,
    ) -> None:
        variant_id = parse_variant_id((callback.data or "").removeprefix("admin:v:z:"))
        valid_states = {
            EditProductVariant.title.state,
            EditProductVariant.sku.state,
            EditProductVariant.price.state,
            EditProductVariant.cost.state,
            EditProductVariant.stock.state,
            EditProductVariant.stock_reason.state,
            EditProductVariant.photo.state,
            EditProductVariant.replace_photo.state,
            EditProductVariant.image_position.state,
        }
        if variant_id is None or await state.get_state() not in valid_states:
            await callback.answer("Редактирование уже не выполняется", show_alert=True)
            return
        await state.clear()
        await show_variant_details(callback, api_gateway_client, variant_id)

    @router.callback_query(F.data.startswith("admin:v:a:"))
    async def activate_variant(callback: CallbackQuery) -> None:
        variant_id = parse_variant_id((callback.data or "").removeprefix("admin:v:a:"))
        if variant_id is None:
            await callback.answer("Некорректный вариант", show_alert=True)
            return
        await update_variant_from_callback(
            callback,
            api_gateway_client,
            variant_id,
            is_active=True,
        )

    @router.callback_query(F.data.startswith("admin:v:x:"))
    async def deactivate_variant(callback: CallbackQuery) -> None:
        variant_id = parse_variant_id((callback.data or "").removeprefix("admin:v:x:"))
        if variant_id is None:
            await callback.answer("Некорректный вариант", show_alert=True)
            return
        await update_variant_from_callback(
            callback,
            api_gateway_client,
            variant_id,
            is_active=False,
        )

    @router.callback_query(F.data.startswith("admin:v:r:"))
    async def request_variant_archive(callback: CallbackQuery) -> None:
        variant_id = parse_variant_id((callback.data or "").removeprefix("admin:v:r:"))
        if variant_id is None:
            await callback.answer("Некорректный вариант", show_alert=True)
            return
        variant = await get_variant_or_show_error(
            callback, api_gateway_client, variant_id
        )
        if variant is None:
            return
        await callback.answer()
        if callback.message is not None:
            await edit_menu(
                callback.message,
                "<b>Архивировать вариант?</b>\n\n"
                "Он исчезнет из каталога, но останется в истории заказов.",
                parse_mode=ParseMode.HTML,
                reply_markup=build_variant_archive_keyboard(variant),
            )

    @router.callback_query(F.data.startswith("admin:v:rc:"))
    async def confirm_variant_archive(callback: CallbackQuery) -> None:
        variant_id = parse_variant_id((callback.data or "").removeprefix("admin:v:rc:"))
        if variant_id is None:
            await callback.answer("Некорректный вариант", show_alert=True)
            return
        try:
            await api_gateway_client.archive_product_variant(variant_id)
        except ApiGatewayAuthenticationError:
            await callback.answer("Ошибка авторизации API", show_alert=True)
            return
        except (ApiGatewayUnavailableError, ApiGatewayResponseError):
            await callback.answer("Не удалось архивировать вариант", show_alert=True)
            return
        await callback.answer("Вариант архивирован")
        if callback.message is not None:
            await edit_menu(
                callback.message,
                "<b>Вариант архивирован</b>\nОн больше не будет виден покупателям.",
                parse_mode=ParseMode.HTML,
                reply_markup=InlineKeyboardMarkup(
                    inline_keyboard=[
                        [
                            InlineKeyboardButton(
                                text="📚 К товарам", callback_data="admin:products"
                            ),
                            InlineKeyboardButton(
                                text="🏠 Главное меню", callback_data="admin:main"
                            ),
                        ]
                    ]
                ),
            )


async def save_variant_update(
    message: Message,
    state: FSMContext,
    api_gateway_client: ApiGatewayClient,
    **fields: object,
) -> None:
    variant_id = parse_variant_id(str((await state.get_data()).get("variant_id", "")))
    if variant_id is None:
        await state.clear()
        await message.answer("Черновик изменения потерян. Открой вариант снова.")
        return
    if message.from_user is None:
        await message.answer("Не удалось определить администратора.")
        return
    try:
        await api_gateway_client.update_product_variant(
            variant_id,
            admin=build_admin_actor(message.from_user),
            **fields,
        )
    except ApiGatewayAuthenticationError:
        await message.answer("Ошибка авторизации API.")
        return
    except (ApiGatewayUnavailableError, ApiGatewayResponseError, ValueError):
        await message.answer("Не удалось обновить вариант. Повтори позже.")
        return
    await state.clear()
    await send_variant_details(message, api_gateway_client, variant_id)


async def upload_variant_photo(
    message: Message,
    state: FSMContext,
    bot: Bot,
    api_gateway_client: ApiGatewayClient,
    media_service_client: MediaServiceClient,
    *,
    max_image_bytes: int,
    replace: bool,
) -> None:
    if not message.photo:
        await message.answer("Отправь фотографию как обычное фото Telegram.")
        return
    photo = message.photo[-1]
    if photo.file_size is not None and photo.file_size > max_image_bytes:
        await message.answer("Фотография слишком большая.")
        return

    draft = await state.get_data()
    variant_id = parse_variant_id(str(draft.get("variant_id", "")))
    image_id = parse_variant_id(str(draft.get("image_id", ""))) if replace else None
    if variant_id is None or (replace and image_id is None):
        await state.clear()
        await message.answer("Черновик изменения потерян. Открой фотографии снова.")
        return

    try:
        previous_image_url: str | None = None
        if image_id is not None:
            variant = await api_gateway_client.get_product_variant(variant_id)
            existing_image = next(
                (item for item in variant.images if item.id == image_id),
                None,
            )
            if existing_image is None:
                await message.answer("Фотография больше не существует.")
                return
            previous_image_url = existing_image.image_url
        telegram_file = await bot.get_file(photo.file_id)
        content = await bot.download_file(telegram_file.file_path)
        content_bytes = content.read()
        if not isinstance(content_bytes, bytes):
            raise TypeError("Telegram returned an invalid file")
        image_url = await media_service_client.upload_image(
            upload_id=uuid4(),
            content=content_bytes,
            content_type="image/jpeg",
        )
        if image_id is not None:
            await api_gateway_client.replace_product_variant_image(
                image_id,
                image_url=image_url,
            )
        else:
            variant = await api_gateway_client.get_product_variant(variant_id)
            await api_gateway_client.add_product_variant_image(
                variant_id,
                image_url=image_url,
                sort_order=len(variant.images),
            )
    except MediaServiceAuthenticationError:
        await message.answer("Ошибка авторизации media service.")
        return
    except (MediaServiceUnavailableError, MediaServiceUploadError):
        await message.answer("Не удалось загрузить фотографию. Повтори позже.")
        return
    except ApiGatewayAuthenticationError:
        await message.answer("Ошибка авторизации API.")
        return
    except (ApiGatewayUnavailableError, ApiGatewayResponseError, TypeError):
        await message.answer("Не удалось сохранить фотографию. Повтори позже.")
        return

    if previous_image_url is not None:
        try:
            await media_service_client.delete_image(image_url=previous_image_url)
        except (
            MediaServiceAuthenticationError,
            MediaServiceDeleteError,
            MediaServiceUnavailableError,
        ):
            await message.answer(
                "Новая фотография сохранена; старый файл пока остался в хранилище."
            )

    await send_photo_manager(message, state, api_gateway_client, variant_id)
