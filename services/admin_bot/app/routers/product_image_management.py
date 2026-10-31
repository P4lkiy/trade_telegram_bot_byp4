from uuid import UUID, uuid4, uuid5

from aiogram import Bot, F, Router, html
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
    AdminProductDetails,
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
from app.states.admin_workflows import EditProductImage
from app.ui.rich_messages import edit_menu, send_menu


def parse_id(value: str | None) -> UUID | None:
    try:
        return UUID(value or "")
    except ValueError:
        return None


def manager_keyboard(
    product: AdminProductDetails, max_images: int
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if len(product.images) < max_images:
        rows.append(
            [
                InlineKeyboardButton(
                    text="➕ Добавить", callback_data=f"ad:p:add:{product.id}"
                )
            ]
        )
    for position, image in enumerate(product.images, start=1):
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"♻️ Заменить {position}", callback_data=f"ad:p:rep:{image.id}"
                ),
                InlineKeyboardButton(
                    text=f"↕️ Позиция {position}", callback_data=f"ad:p:mov:{image.id}"
                ),
            ]
        )
        if len(product.images) > 1:
            rows.append(
                [
                    InlineKeyboardButton(
                        text=f"🗑️ Удалить {position}",
                        callback_data=f"ad:p:del:{image.id}",
                    )
                ]
            )
    rows.append(
        [
            InlineKeyboardButton(
                text="⬅️ К товару", callback_data=f"admin:p:o:{product.id}"
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def manager_text(product: AdminProductDetails) -> str:
    return (
        f"<b>Фотографии: {html.quote(product.title)}</b>\n\n"
        f"Всего: {len(product.images)}. Первая фотография показывается основной."
    )


def cancel_keyboard(product_id: UUID) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✖️ Отменить", callback_data=f"ad:p:im:{product_id}"
                )
            ]
        ]
    )


def register_product_image_handlers(
    router: Router,
    api_gateway_client: ApiGatewayClient,
    media_service_client: MediaServiceClient,
    *,
    max_image_bytes: int,
    max_images: int,
) -> None:
    async def get_product(product_id: UUID) -> AdminProductDetails | None:
        try:
            return await api_gateway_client.get_product(product_id)
        except (
            ApiGatewayAuthenticationError,
            ApiGatewayUnavailableError,
            ApiGatewayResponseError,
        ):
            return None

    async def show_manager(
        callback: CallbackQuery, product_id: UUID, state: FSMContext
    ) -> None:
        product = await get_product(product_id)
        if product is None:
            await callback.answer("Товар недоступен", show_alert=True)
            return
        await state.clear()
        await state.update_data(product_id=str(product_id))
        await callback.answer()
        if callback.message is not None:
            await edit_menu(
                callback.message,
                manager_text(product),
                parse_mode=ParseMode.HTML,
                reply_markup=manager_keyboard(product, max_images),
            )

    async def get_selected_image(state: FSMContext, image_id: UUID):
        product_id = parse_id((await state.get_data()).get("product_id"))
        if product_id is None:
            return None
        product = await get_product(product_id)
        if product is None:
            return None
        image = next((item for item in product.images if item.id == image_id), None)
        return (product, image) if image is not None else None

    @router.callback_query(F.data.startswith("ad:p:im:"))
    async def open_product_images(callback: CallbackQuery, state: FSMContext) -> None:
        product_id = parse_id((callback.data or "").removeprefix("ad:p:im:"))
        if product_id is None:
            await callback.answer("Некорректный товар", show_alert=True)
            return
        await show_manager(callback, product_id, state)

    @router.callback_query(F.data.startswith("ad:p:add:"))
    async def begin_add_image(callback: CallbackQuery, state: FSMContext) -> None:
        product_id = parse_id((callback.data or "").removeprefix("ad:p:add:"))
        product = await get_product(product_id) if product_id is not None else None
        if product is None or len(product.images) >= max_images:
            await callback.answer("Добавление недоступно", show_alert=True)
            return
        await state.clear()
        await state.update_data(product_id=str(product_id), upload_id=str(uuid4()))
        await state.set_state(EditProductImage.add)
        await callback.answer()
        if callback.message is not None:
            await edit_menu(
                callback.message,
                "<b>Новая фотография</b>\nОтправьте её как обычное фото Telegram.",
                parse_mode=ParseMode.HTML,
                reply_markup=cancel_keyboard(product_id),
            )

    @router.callback_query(F.data.startswith("ad:p:rep:"))
    async def begin_replace_image(callback: CallbackQuery, state: FSMContext) -> None:
        image_id = parse_id((callback.data or "").removeprefix("ad:p:rep:"))
        selected = await get_selected_image(state, image_id) if image_id else None
        if selected is None:
            await callback.answer(
                "Фотография недоступна. Откройте товар заново.", show_alert=True
            )
            return
        product, _ = selected
        await state.update_data(image_id=str(image_id), upload_id=str(uuid4()))
        await state.set_state(EditProductImage.replace)
        await callback.answer()
        if callback.message is not None:
            await edit_menu(
                callback.message,
                "<b>Заменить фотографию</b>\nОтправьте новое фото Telegram.",
                parse_mode=ParseMode.HTML,
                reply_markup=cancel_keyboard(product.id),
            )

    @router.message(EditProductImage.add, F.photo)
    @router.message(EditProductImage.replace, F.photo)
    async def save_image(message: Message, state: FSMContext, bot: Bot) -> None:
        data = await state.get_data()
        product_id = parse_id(data.get("product_id"))
        image_id = parse_id(data.get("image_id"))
        upload_id = parse_id(data.get("upload_id"))
        replacing = await state.get_state() == EditProductImage.replace.state
        if product_id is None or upload_id is None or (replacing and image_id is None):
            await state.clear()
            await message.answer("Сценарий истёк. Откройте товар заново.")
            return
        photo = message.photo[-1]
        if photo.file_size is not None and photo.file_size > max_image_bytes:
            await message.answer("Фотография слишком большая.")
            return
        product = await get_product(product_id)
        if product is None:
            await message.answer("Товар недоступен. Попробуйте позже.")
            return
        old_image = next((item for item in product.images if item.id == image_id), None)
        if replacing and old_image is None:
            await message.answer("Исходная фотография удалена. Откройте товар заново.")
            return
        if not replacing and len(product.images) >= max_images:
            await message.answer("Достигнут лимит фотографий.")
            return
        try:
            telegram_file = await bot.get_file(photo.file_id)
            content = await bot.download_file(telegram_file.file_path)
            image_bytes = content.read() if content is not None else b""
            if not image_bytes or len(image_bytes) > max_image_bytes:
                await message.answer("Не удалось получить подходящую фотографию.")
                return
            image_url = await media_service_client.upload_image(
                upload_id=uuid5(upload_id, photo.file_unique_id),
                content=image_bytes,
                content_type="image/jpeg",
            )
            if replacing:
                if old_image.image_url != image_url:
                    await api_gateway_client.replace_product_image(
                        image_id, image_url=image_url
                    )
            else:
                if not any(item.image_url == image_url for item in product.images):
                    await api_gateway_client.add_product_image(
                        product_id, image_url=image_url, sort_order=len(product.images)
                    )
        except TelegramAPIError:
            await message.answer(
                "Не удалось скачать фото из Telegram. Повторите отправку."
            )
            return
        except MediaServiceAuthenticationError:
            await message.answer("Ошибка авторизации media service.")
            return
        except (MediaServiceUnavailableError, MediaServiceUploadError):
            await message.answer("Не удалось загрузить фото. Повторите отправку.")
            return
        except ApiGatewayAuthenticationError:
            try:
                await media_service_client.delete_image(image_url=image_url)
            except (
                MediaServiceAuthenticationError,
                MediaServiceUnavailableError,
                MediaServiceDeleteError,
            ):
                pass
            await message.answer("Ошибка авторизации API.")
            return
        except (ApiGatewayUnavailableError, ApiGatewayResponseError):
            current = await get_product(product_id)
            if current is not None and (
                (
                    replacing
                    and any(
                        item.id == image_id and item.image_url == image_url
                        for item in current.images
                    )
                )
                or (
                    not replacing
                    and any(item.image_url == image_url for item in current.images)
                )
            ):
                pass
            else:
                if current is not None and not any(
                    item.image_url == image_url for item in current.images
                ):
                    try:
                        await media_service_client.delete_image(image_url=image_url)
                    except (
                        MediaServiceAuthenticationError,
                        MediaServiceUnavailableError,
                        MediaServiceDeleteError,
                    ):
                        pass
                await message.answer(
                    "Не удалось подтвердить сохранение. Откройте галерею и проверьте фото."
                )
                return
        await state.clear()
        if old_image is not None and old_image.image_url != image_url:
            try:
                await media_service_client.delete_image(image_url=old_image.image_url)
            except (
                MediaServiceAuthenticationError,
                MediaServiceUnavailableError,
                MediaServiceDeleteError,
            ):
                await message.answer(
                    "Фото обновлено, но старый файл остался в хранилище."
                )
        updated = await get_product(product_id)
        if updated is None:
            await message.answer("Фото сохранено. Откройте товар для просмотра.")
            return
        await send_menu(
            message,
            manager_text(updated),
            parse_mode=ParseMode.HTML,
            reply_markup=manager_keyboard(updated, max_images),
        )

    @router.callback_query(F.data.startswith("ad:p:mov:"))
    async def begin_move_image(callback: CallbackQuery, state: FSMContext) -> None:
        image_id = parse_id((callback.data or "").removeprefix("ad:p:mov:"))
        selected = await get_selected_image(state, image_id) if image_id else None
        if selected is None:
            await callback.answer("Фотография недоступна", show_alert=True)
            return
        product, _ = selected
        await state.update_data(image_id=str(image_id))
        await state.set_state(EditProductImage.position)
        await callback.answer()
        if callback.message is not None:
            await edit_menu(
                callback.message,
                f"<b>Порядок фотографий</b>\nВведите место от 1 до {len(product.images)}.",
                parse_mode=ParseMode.HTML,
                reply_markup=cancel_keyboard(product.id),
            )

    @router.message(EditProductImage.position, F.text)
    async def save_image_position(message: Message, state: FSMContext) -> None:
        data = await state.get_data()
        image_id = parse_id(data.get("image_id"))
        product_id = parse_id(data.get("product_id"))
        selected = await get_selected_image(state, image_id) if image_id else None
        if selected is None or product_id is None:
            await state.clear()
            await message.answer("Сценарий истёк. Откройте товар заново.")
            return
        product, _ = selected
        value = (message.text or "").strip()
        if not value.isdecimal() or not 1 <= int(value) <= len(product.images):
            await message.answer("Укажите существующий номер фотографии.")
            return
        try:
            await api_gateway_client.move_product_image(
                image_id, position=int(value) - 1
            )
        except (
            ApiGatewayAuthenticationError,
            ApiGatewayUnavailableError,
            ApiGatewayResponseError,
        ):
            await message.answer("Не удалось изменить порядок.")
            return
        await state.clear()
        updated = await get_product(product_id)
        await send_menu(
            message,
            manager_text(updated)
            if updated
            else "Порядок сохранён. Откройте товар заново.",
            parse_mode=ParseMode.HTML,
            reply_markup=manager_keyboard(updated, max_images) if updated else None,
        )

    @router.callback_query(F.data.startswith("ad:p:del:"))
    async def request_delete_image(callback: CallbackQuery, state: FSMContext) -> None:
        image_id = parse_id((callback.data or "").removeprefix("ad:p:del:"))
        selected = await get_selected_image(state, image_id) if image_id else None
        if selected is None:
            await callback.answer("Фотография недоступна", show_alert=True)
            return
        product, _ = selected
        if len(product.images) <= 1:
            await callback.answer(
                "Последнюю фотографию удалить нельзя", show_alert=True
            )
            return
        await callback.answer()
        if callback.message is not None:
            await edit_menu(
                callback.message,
                "<b>Удалить фотографию?</b>",
                parse_mode=ParseMode.HTML,
                reply_markup=InlineKeyboardMarkup(
                    inline_keyboard=[
                        [
                            InlineKeyboardButton(
                                text="🗑️ Удалить", callback_data=f"ad:p:delok:{image_id}"
                            )
                        ],
                        [
                            InlineKeyboardButton(
                                text="✖️ Отменить", callback_data=f"ad:p:im:{product.id}"
                            )
                        ],
                    ]
                ),
            )

    @router.callback_query(F.data.startswith("ad:p:delok:"))
    async def confirm_delete_image(callback: CallbackQuery, state: FSMContext) -> None:
        image_id = parse_id((callback.data or "").removeprefix("ad:p:delok:"))
        selected = await get_selected_image(state, image_id) if image_id else None
        if selected is None:
            await callback.answer("Фотография недоступна", show_alert=True)
            return
        product, image = selected
        if len(product.images) <= 1:
            await callback.answer(
                "Последнюю фотографию удалить нельзя", show_alert=True
            )
            return
        try:
            await api_gateway_client.delete_product_image(image.id)
        except (
            ApiGatewayAuthenticationError,
            ApiGatewayUnavailableError,
            ApiGatewayResponseError,
        ):
            await callback.answer("Не удалось удалить фото", show_alert=True)
            return
        try:
            await media_service_client.delete_image(image_url=image.image_url)
        except (
            MediaServiceAuthenticationError,
            MediaServiceUnavailableError,
            MediaServiceDeleteError,
        ):
            if callback.message is not None:
                await callback.message.answer(
                    "Запись удалена, файл пока остался в хранилище."
                )
        await show_manager(callback, product.id, state)
