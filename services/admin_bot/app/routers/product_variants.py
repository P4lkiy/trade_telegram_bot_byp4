import re
from decimal import Decimal, InvalidOperation
from uuid import UUID, uuid4

from aiogram import Bot, F, Router, html
from aiogram.enums import ParseMode
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    User,
)

from app.clients.api_gateway import (
    AdminActor,
    AdminProductSummary,
    ApiGatewayAuthenticationError,
    ApiGatewayClient,
    ApiGatewayResponseError,
    ApiGatewayUnavailableError,
    CreatedProductVariant,
)
from app.clients.media_service import (
    MediaServiceAuthenticationError,
    MediaServiceClient,
    MediaServiceDeleteError,
    MediaServiceUnavailableError,
    MediaServiceUploadError,
)
from app.states.product_variants import CreateProductVariant
from app.ui.admin_menu import MAIN_MENU_TEXT, build_main_menu
from app.ui.rich_messages import edit_menu, send_menu

MAX_TITLE_LENGTH = 256
MAX_SKU_LENGTH = 64
MAX_STOCK_QUANTITY = 1_000_000
_MONEY_PATTERN = re.compile(r"^\d+(?:[.,]\d{1,2})?$")
_SKU_PATTERN = re.compile(r"^[A-Z0-9][A-Z0-9_-]{0,63}$")


def build_product_selection_keyboard(
    products: tuple[AdminProductSummary, ...],
) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text=("✅ " if product.is_active else "🗃️ ") + product.title[:48],
                callback_data=f"admin:variant:product:{product.id}",
            )
        ]
        for product in products
    ]
    rows.append(
        [
            InlineKeyboardButton(
                text="⬅️ К товарам",
                callback_data="admin:products",
            ),
            InlineKeyboardButton(text="🏠 Главное меню", callback_data="admin:main"),
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def build_photo_keyboard(image_count: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=f"👁️ Предпросмотр ({image_count})",
                    callback_data="admin:variant:preview",
                )
            ],
            [
                InlineKeyboardButton(
                    text="✖️ Отменить", callback_data="admin:variant:cancel"
                )
            ],
        ]
    )


def build_confirmation_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ Создать вариант",
                    callback_data="admin:variant:confirm",
                    style="success",
                )
            ],
            [
                InlineKeyboardButton(
                    text="✖️ Отменить", callback_data="admin:variant:cancel"
                )
            ],
        ]
    )


def parse_money_to_minor_units(value: str, *, allow_zero: bool) -> int | None:
    normalized_value = value.strip()
    if not _MONEY_PATTERN.fullmatch(normalized_value):
        return None

    try:
        amount = Decimal(normalized_value.replace(",", "."))
    except InvalidOperation:
        return None

    minor_units = amount * 100
    if minor_units != minor_units.to_integral_value():
        return None

    parsed_value = int(minor_units)
    if parsed_value < 0 or (parsed_value == 0 and not allow_zero):
        return None
    return parsed_value


def parse_stock_quantity(value: str) -> int | None:
    normalized_value = value.strip()
    if not normalized_value.isdecimal():
        return None

    quantity = int(normalized_value)
    if quantity > MAX_STOCK_QUANTITY:
        return None
    return quantity


def build_admin_actor(admin_user: User) -> AdminActor:
    return AdminActor(
        telegram_user_id=admin_user.id,
        telegram_username=admin_user.username,
        first_name=admin_user.first_name,
        last_name=admin_user.last_name,
        language_code=admin_user.language_code,
    )


def build_variant_preview(draft: dict[str, object]) -> str:
    price_amount = int(draft["price_amount"])
    cost_amount = int(draft["cost_amount"])
    stock_quantity = int(draft["stock_quantity"])
    images = draft["images"]
    if not isinstance(images, list):
        raise TypeError("Variant draft images must be a list")

    warning = ""
    if cost_amount > price_amount:
        warning = "\n\n⚠️ Себестоимость выше цены продажи."

    return (
        "<b>Проверь вариант</b>\n\n"
        f"Товар: {html.quote(str(draft['product_title']))}\n"
        f"Название: {html.quote(str(draft['title']))}\n"
        f"SKU: {html.code(str(draft['sku']))}\n"
        f"Цена: {price_amount / 100:.2f} EUR\n"
        f"Себестоимость: {cost_amount / 100:.2f} EUR\n"
        f"Остаток: {stock_quantity}\n"
        f"Фотографий: {len(images)}"
        f"{warning}"
    )


async def edit_callback_message(
    callback: CallbackQuery,
    text: str,
    reply_markup: InlineKeyboardMarkup,
) -> None:
    await callback.answer()
    if callback.message is not None:
        await edit_menu(
            callback.message,
            text,
            parse_mode=ParseMode.HTML,
            reply_markup=reply_markup,
        )


async def begin_product_variant_creation(
    callback: CallbackQuery,
    api_gateway_client: ApiGatewayClient,
) -> None:
    try:
        products = await api_gateway_client.list_products()
    except ApiGatewayAuthenticationError:
        await callback.answer("Ошибка авторизации API", show_alert=True)
        return
    except (ApiGatewayUnavailableError, ApiGatewayResponseError):
        await callback.answer("Каталог временно недоступен", show_alert=True)
        return

    if not products:
        await edit_callback_message(
            callback,
            "<b>Нет товаров</b>\nСначала создай основной товар, затем добавь к нему вариант.",
            InlineKeyboardMarkup(
                inline_keyboard=[
                    [
                        InlineKeyboardButton(
                            text="⬅️ К товарам", callback_data="admin:products"
                        )
                    ]
                ]
            ),
        )
        return

    await edit_callback_message(
        callback,
        "<b>Добавить вариант</b>\nВыбери товар, к которому он относится.",
        build_product_selection_keyboard(products),
    )


def register_product_variant_handlers(
    router: Router,
    api_gateway_client: ApiGatewayClient,
    media_service_client: MediaServiceClient,
    max_images: int,
    max_image_bytes: int,
) -> None:
    @router.callback_query(F.data == "admin:products-add-variant")
    async def select_product(callback: CallbackQuery) -> None:
        await begin_product_variant_creation(callback, api_gateway_client)

    @router.callback_query(F.data.startswith("admin:variant:product:"))
    async def select_variant_product(
        callback: CallbackQuery,
        state: FSMContext,
    ) -> None:
        product_id_value = (
            callback.data.removeprefix("admin:variant:product:")
            if callback.data
            else ""
        )
        try:
            product_id = UUID(product_id_value)
        except ValueError:
            await callback.answer("Некорректный товар", show_alert=True)
            return

        try:
            products = await api_gateway_client.list_products()
        except (
            ApiGatewayAuthenticationError,
            ApiGatewayUnavailableError,
            ApiGatewayResponseError,
        ):
            await callback.answer("Не удалось проверить товар", show_alert=True)
            return

        product = next((item for item in products if item.id == product_id), None)
        if product is None:
            await callback.answer("Товар больше недоступен", show_alert=True)
            return

        await state.clear()
        await state.update_data(
            draft_id=str(uuid4()),
            product_id=str(product.id),
            product_title=product.title,
            images=[],
        )
        await state.set_state(CreateProductVariant.title)
        await edit_callback_message(
            callback,
            "<b>Название варианта</b>\nНапример: Твёрдая обложка. До 256 символов.",
            InlineKeyboardMarkup(
                inline_keyboard=[
                    [
                        InlineKeyboardButton(
                            text="✖️ Отменить", callback_data="admin:variant:cancel"
                        )
                    ]
                ]
            ),
        )

    @router.message(CreateProductVariant.title, F.text)
    async def receive_variant_title(message: Message, state: FSMContext) -> None:
        title = (message.text or "").strip()
        if not title or len(title) > MAX_TITLE_LENGTH:
            await message.answer("Название должно содержать от 1 до 256 символов.")
            return

        await state.update_data(title=title)
        await state.set_state(CreateProductVariant.sku)
        await message.answer(
            "<b>SKU</b>\nУникальный артикул: латинские буквы, цифры, <code>-</code> или <code>_</code>.",
            parse_mode=ParseMode.HTML,
        )

    @router.message(CreateProductVariant.sku, F.text)
    async def receive_variant_sku(message: Message, state: FSMContext) -> None:
        sku = (message.text or "").strip().upper()
        if not _SKU_PATTERN.fullmatch(sku):
            await message.answer(
                "SKU должен содержать 1-64 символа: A-Z, 0-9, - или _."
            )
            return

        await state.update_data(sku=sku)
        await state.set_state(CreateProductVariant.price)
        await message.answer(
            "<b>Цена продажи</b>\nВведи сумму в EUR, например <code>19.99</code>.",
            parse_mode=ParseMode.HTML,
        )

    @router.message(CreateProductVariant.price, F.text)
    async def receive_variant_price(message: Message, state: FSMContext) -> None:
        price_amount = parse_money_to_minor_units(message.text or "", allow_zero=False)
        if price_amount is None:
            await message.answer(
                "Укажи цену больше нуля с точностью до цента, например <code>19.99</code>.",
                parse_mode=ParseMode.HTML,
            )
            return

        await state.update_data(price_amount=price_amount)
        await state.set_state(CreateProductVariant.cost)
        await message.answer(
            "<b>Себестоимость</b>\nВведи сумму в EUR, например <code>8.50</code>.",
            parse_mode=ParseMode.HTML,
        )

    @router.message(CreateProductVariant.cost, F.text)
    async def receive_variant_cost(message: Message, state: FSMContext) -> None:
        cost_amount = parse_money_to_minor_units(message.text or "", allow_zero=True)
        if cost_amount is None:
            await message.answer(
                "Укажи себестоимость с точностью до цента, например <code>8.50</code>.",
                parse_mode=ParseMode.HTML,
            )
            return

        await state.update_data(cost_amount=cost_amount)
        await state.set_state(CreateProductVariant.stock)
        await message.answer(
            "<b>Остаток</b>\nУкажи целое число от 0 до 1 000 000.",
            parse_mode=ParseMode.HTML,
        )

    @router.message(CreateProductVariant.stock, F.text)
    async def receive_variant_stock(message: Message, state: FSMContext) -> None:
        stock_quantity = parse_stock_quantity(message.text or "")
        if stock_quantity is None:
            await message.answer("Укажи целое число от 0 до 1 000 000.")
            return

        await state.update_data(stock_quantity=stock_quantity)
        await state.set_state(CreateProductVariant.photos)
        await send_menu(
            message,
            "<b>Фотографии</b>\nОтправь до "
            f"{max_images} фотографий как обычные фото Telegram. Затем нажми «Предпросмотр».",
            parse_mode=ParseMode.HTML,
            reply_markup=build_photo_keyboard(0),
        )

    @router.message(CreateProductVariant.photos, F.photo)
    async def receive_variant_photo(message: Message, state: FSMContext) -> None:
        photo = message.photo[-1]
        if photo.file_size is not None and photo.file_size > max_image_bytes:
            await message.answer("Фотография слишком большая.")
            return

        draft = await state.get_data()
        images = draft.get("images", [])
        if not isinstance(images, list):
            await state.clear()
            await message.answer("Черновик повреждён. Начни создание варианта заново.")
            return

        if len(images) >= max_images:
            await message.answer(f"Можно добавить не больше {max_images} фотографий.")
            return

        if any(
            isinstance(image, dict)
            and image.get("file_unique_id") == photo.file_unique_id
            for image in images
        ):
            await message.answer("Эта фотография уже добавлена.")
            return

        images.append(
            {
                "file_id": photo.file_id,
                "file_unique_id": photo.file_unique_id,
                "upload_id": str(uuid4()),
            }
        )
        await state.update_data(images=images)
        await send_menu(
            message,
            f"Фотография добавлена: {len(images)} из {max_images}.",
            reply_markup=build_photo_keyboard(len(images)),
        )

    @router.callback_query(
        CreateProductVariant.photos,
        F.data == "admin:variant:preview",
    )
    async def preview_variant(callback: CallbackQuery, state: FSMContext) -> None:
        draft = await state.get_data()
        images = draft.get("images", [])
        if not isinstance(images, list) or not images:
            await callback.answer("Добавь хотя бы одну фотографию", show_alert=True)
            return

        try:
            preview = build_variant_preview(draft)
        except (KeyError, TypeError, ValueError):
            await state.clear()
            await callback.answer("Черновик повреждён", show_alert=True)
            return

        await state.set_state(CreateProductVariant.confirmation)
        await edit_callback_message(callback, preview, build_confirmation_keyboard())

    @router.callback_query(
        CreateProductVariant.confirmation,
        F.data == "admin:variant:confirm",
    )
    async def confirm_variant(
        callback: CallbackQuery,
        state: FSMContext,
        bot: Bot,
    ) -> None:
        admin_user = callback.from_user
        if admin_user is None or callback.message is None:
            return

        draft = await state.get_data()
        if draft.get("submitting"):
            await callback.answer("Вариант уже создаётся", show_alert=True)
            return

        images = draft.get("images")
        if not isinstance(images, list) or not images:
            await callback.answer("Добавь хотя бы одну фотографию", show_alert=True)
            return

        await state.update_data(submitting=True)
        await callback.answer("Загружаю фотографии...")
        try:
            image_urls: list[str] = []
            for image in images:
                if not isinstance(image, dict):
                    raise TypeError("Invalid image draft")

                file_id = image.get("file_id")
                upload_id = image.get("upload_id")
                if not isinstance(file_id, str) or not isinstance(upload_id, str):
                    raise TypeError("Invalid image draft")

                telegram_file = await bot.get_file(file_id)
                content = await bot.download_file(telegram_file.file_path)
                content_bytes = content.read()
                if not isinstance(content_bytes, bytes):
                    raise TypeError("Telegram returned an invalid file")

                image_urls.append(
                    await media_service_client.upload_image(
                        upload_id=UUID(upload_id),
                        content=content_bytes,
                        content_type="image/jpeg",
                    )
                )

            created_variant = await api_gateway_client.create_product_variant(
                product_id=UUID(str(draft["product_id"])),
                admin=build_admin_actor(admin_user),
                sku=str(draft["sku"]),
                title=str(draft["title"]),
                price_amount=int(draft["price_amount"]),
                cost_amount=int(draft["cost_amount"]),
                stock_quantity=int(draft["stock_quantity"]),
                image_urls=tuple(image_urls),
            )
        except MediaServiceAuthenticationError:
            await state.update_data(submitting=False)
            await edit_menu(callback.message, "Ошибка авторизации media service.")
            return
        except (MediaServiceUnavailableError, MediaServiceUploadError):
            for image_url in image_urls:
                try:
                    await media_service_client.delete_image(image_url=image_url)
                except (
                    MediaServiceAuthenticationError,
                    MediaServiceUnavailableError,
                    MediaServiceDeleteError,
                ):
                    pass
            await state.update_data(submitting=False)
            await edit_menu(
                callback.message,
                "Не удалось загрузить фотографии. Повтори подтверждение позже.",
                reply_markup=build_confirmation_keyboard(),
            )
            return
        except ApiGatewayAuthenticationError:
            for image_url in image_urls:
                try:
                    await media_service_client.delete_image(image_url=image_url)
                except (
                    MediaServiceAuthenticationError,
                    MediaServiceUnavailableError,
                    MediaServiceDeleteError,
                ):
                    pass
            await state.update_data(submitting=False)
            await edit_menu(callback.message, "Ошибка авторизации API.")
            return
        except (ApiGatewayUnavailableError, ApiGatewayResponseError):
            lookup_succeeded = True
            try:
                existing = await api_gateway_client.get_product_variant_by_sku(
                    str(draft["sku"])
                )
            except (
                ApiGatewayAuthenticationError,
                ApiGatewayUnavailableError,
                ApiGatewayResponseError,
            ):
                existing = None
                lookup_succeeded = False
            if (
                existing is not None
                and existing.product_id == UUID(str(draft["product_id"]))
                and existing.title == draft["title"]
                and tuple(image.image_url for image in existing.images)
                == tuple(image_urls)
            ):
                created_variant = CreatedProductVariant(
                    id=existing.id,
                    product_id=existing.product_id,
                    sku=existing.sku,
                    title=existing.title,
                    price_amount=existing.price_amount,
                    cost_amount=existing.cost_amount,
                    currency=existing.currency,
                    stock_quantity=existing.stock_quantity,
                    image_urls=tuple(image_urls),
                )
            else:
                if lookup_succeeded:
                    referenced_urls = (
                        {image.image_url for image in existing.images}
                        if existing is not None
                        else set()
                    )
                    for image_url in set(image_urls) - referenced_urls:
                        try:
                            await media_service_client.delete_image(image_url=image_url)
                        except (
                            MediaServiceAuthenticationError,
                            MediaServiceUnavailableError,
                            MediaServiceDeleteError,
                        ):
                            pass
                await state.update_data(submitting=False)
                await edit_menu(
                    callback.message,
                    "Не удалось подтвердить создание варианта. Проверь каталог и повтори попытку.",
                    reply_markup=build_confirmation_keyboard(),
                )
                return
        except (ValueError, TypeError):
            await state.update_data(submitting=False)
            await edit_menu(
                callback.message,
                "Не удалось создать вариант. Проверь данные и попробуй ещё раз.",
                reply_markup=build_confirmation_keyboard(),
            )
            return

        await state.clear()
        await edit_menu(
            callback.message,
            "<b>Вариант создан</b>\n\n"
            f"{html.quote(created_variant.title)}\n"
            f"SKU: {html.code(created_variant.sku)}\n"
            f"Фотографий: {len(created_variant.image_urls)}\n\n"
            f"{MAIN_MENU_TEXT}",
            parse_mode=ParseMode.HTML,
            reply_markup=build_main_menu(),
        )

    @router.callback_query(F.data == "admin:variant:cancel")
    async def cancel_variant_creation(
        callback: CallbackQuery,
        state: FSMContext,
    ) -> None:
        await state.clear()
        await edit_callback_message(
            callback,
            "Создание варианта отменено.",
            InlineKeyboardMarkup(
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
