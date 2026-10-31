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
    AdminProductDetails,
    AdminProductSummary,
    ApiGatewayAuthenticationError,
    ApiGatewayClient,
    ApiGatewayResponseError,
    ApiGatewayUnavailableError,
)
from app.states.admin_workflows import EditProduct, SearchProduct
from app.ui.rich_messages import edit_menu, send_menu

MAX_PRODUCT_TITLE_LENGTH = 256
MAX_PRODUCT_DESCRIPTION_LENGTH = 5_000
PRODUCT_PAGE_SIZE = 10
VARIANT_PAGE_SIZE = 10


def build_products_keyboard(
    products: tuple[AdminProductSummary, ...],
    *,
    page_kind: str | None = None,
    offset: int = 0,
    has_more: bool = False,
) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text=("✅ " if product.is_active else "🗃️ ") + product.title[:56],
                callback_data=f"admin:p:o:{product.id}",
            )
        ]
        for product in products
    ]
    if page_kind is not None:
        navigation = []
        if offset:
            navigation.append(
                InlineKeyboardButton(
                    text="⬅️ Назад",
                    callback_data=f"admin:p:page:{page_kind}:{offset - PRODUCT_PAGE_SIZE}",
                )
            )
        if has_more:
            navigation.append(
                InlineKeyboardButton(
                    text="Далее ➡️",
                    callback_data=f"admin:p:page:{page_kind}:{offset + PRODUCT_PAGE_SIZE}",
                )
            )
        if navigation:
            rows.append(navigation)
    rows.append(
        [
            InlineKeyboardButton(text="⬅️ К товарам", callback_data="admin:products"),
            InlineKeyboardButton(text="🏠 Главное меню", callback_data="admin:main"),
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def build_product_details_keyboard(
    product: AdminProductDetails,
    *,
    variant_offset: int = 0,
) -> InlineKeyboardMarkup:
    active_action = "deactivate" if product.is_active else "activate"
    active_label = (
        "⏸️ Скрыть из каталога" if product.is_active else "▶️ Вернуть в каталог"
    )
    variant_rows = [
        [
            InlineKeyboardButton(
                text=("✅ " if variant.is_active else "🗃️ ") + variant.title[:48],
                callback_data=f"admin:v:o:{variant.id}",
            )
        ]
        for variant in product.variants[
            variant_offset : variant_offset + VARIANT_PAGE_SIZE
        ]
    ]
    variant_navigation = []
    if variant_offset:
        variant_navigation.append(
            InlineKeyboardButton(
                text="⬅️ Варианты",
                callback_data=f"admin:p:v:{variant_offset - VARIANT_PAGE_SIZE}:{product.id}",
            )
        )
    if variant_offset + VARIANT_PAGE_SIZE < len(product.variants):
        variant_navigation.append(
            InlineKeyboardButton(
                text="Варианты ➡️",
                callback_data=f"admin:p:v:{variant_offset + VARIANT_PAGE_SIZE}:{product.id}",
            )
        )
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✏️ Изменить название",
                    callback_data=f"admin:p:t:{product.id}",
                )
            ],
            [
                InlineKeyboardButton(
                    text="📝 Изменить описание",
                    callback_data=f"admin:p:d:{product.id}",
                )
            ],
            [
                InlineKeyboardButton(
                    text="🖼️ Фотографии",
                    callback_data=f"ad:p:im:{product.id}",
                )
            ],
            [
                InlineKeyboardButton(
                    text=active_label,
                    callback_data=(
                        f"admin:p:a:{product.id}"
                        if active_action == "activate"
                        else f"admin:p:x:{product.id}"
                    ),
                )
            ],
            [
                InlineKeyboardButton(
                    text="➕ Добавить вариант",
                    callback_data="admin:products-add-variant",
                )
            ],
            *variant_rows,
            *([variant_navigation] if variant_navigation else []),
            [
                InlineKeyboardButton(
                    text="🗃️ Архивировать товар",
                    callback_data=f"admin:p:r:{product.id}",
                )
            ],
            [
                InlineKeyboardButton(
                    text="⬅️ К последним товарам",
                    callback_data="admin:products-list",
                ),
                InlineKeyboardButton(
                    text="🏠 Главное меню", callback_data="admin:main"
                ),
            ],
        ]
    )


def build_archive_confirmation_keyboard(product_id: UUID) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🗃️ Да, архивировать",
                    callback_data=f"admin:p:rc:{product_id}",
                    style="danger",
                )
            ],
            [
                InlineKeyboardButton(
                    text="⬅️ Назад к товару",
                    callback_data=f"admin:p:o:{product_id}",
                )
            ],
        ]
    )


def build_edit_cancel_keyboard(product_id: UUID) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✖️ Отменить",
                    callback_data=f"admin:p:c:{product_id}",
                )
            ]
        ]
    )


def format_product_list(title: str, products: tuple[AdminProductSummary, ...]) -> str:
    if not products:
        return f"<b>{title}</b>\n\nНичего не найдено."
    return f"<b>{title}</b>\n\nВыбери товар для управления."


def format_product_details(
    product: AdminProductDetails, *, variant_offset: int = 0
) -> str:
    description = product.description or "не указано"
    if len(description) > 1_500:
        description = description[:1_500] + "…"
    variants = (
        "\n".join(
            "- "
            f"{'✅' if variant.is_active else '🗃️'} "
            f"{html.quote(variant.title[:80])} · {variant.price_amount / 100:.2f} "
            f"{html.quote(variant.currency)} · доступно: {variant.available_quantity}"
            for variant in product.variants[
                variant_offset : variant_offset + VARIANT_PAGE_SIZE
            ]
        )
        or "Вариантов пока нет."
    )
    return (
        f"<b>{html.quote(product.title)}</b>\n\n"
        f"Статус: {'активен' if product.is_active else 'в архиве'}\n"
        f"Slug: {html.code(product.slug)}\n"
        f"Описание: {html.quote(description)}\n"
        f"Фотографий: {len(product.images)}\n\n"
        f"<b>Варианты</b> ({len(product.variants)})\n{variants}"
    )


def parse_product_id(value: str | None) -> UUID | None:
    try:
        return UUID(value or "")
    except ValueError:
        return None


async def get_products_or_show_error(
    callback: CallbackQuery,
    api_gateway_client: ApiGatewayClient,
    *,
    limit: int = 50,
    offset: int = 0,
    recent_first: bool = False,
    is_active: bool | None = None,
    search: str | None = None,
) -> tuple[AdminProductSummary, ...] | None:
    try:
        return await api_gateway_client.list_products(
            limit=limit,
            offset=offset,
            recent_first=recent_first,
            is_active=is_active,
            search=search,
        )
    except ApiGatewayAuthenticationError:
        await callback.answer("Ошибка авторизации API", show_alert=True)
    except (ApiGatewayUnavailableError, ApiGatewayResponseError):
        await callback.answer("Каталог временно недоступен", show_alert=True)
    return None


async def show_product_details(
    callback: CallbackQuery,
    api_gateway_client: ApiGatewayClient,
    product_id: UUID,
    *,
    variant_offset: int = 0,
) -> None:
    try:
        product = await api_gateway_client.get_product(product_id)
    except ApiGatewayAuthenticationError:
        await callback.answer("Ошибка авторизации API", show_alert=True)
        return
    except (ApiGatewayUnavailableError, ApiGatewayResponseError):
        await callback.answer("Товар временно недоступен", show_alert=True)
        return

    await callback.answer()
    if callback.message is not None:
        await edit_menu(
            callback.message,
            format_product_details(product, variant_offset=variant_offset),
            parse_mode=ParseMode.HTML,
            reply_markup=build_product_details_keyboard(
                product, variant_offset=variant_offset
            ),
        )


async def update_product_or_show_error(
    callback: CallbackQuery,
    api_gateway_client: ApiGatewayClient,
    product_id: UUID,
    **fields: object,
) -> None:
    try:
        product = await api_gateway_client.update_product(product_id, **fields)
    except ApiGatewayAuthenticationError:
        await callback.answer("Ошибка авторизации API", show_alert=True)
        return
    except (ApiGatewayUnavailableError, ApiGatewayResponseError, ValueError):
        await callback.answer("Не удалось обновить товар", show_alert=True)
        return

    await callback.answer("Товар обновлён")
    if callback.message is not None:
        await edit_menu(
            callback.message,
            format_product_details(product),
            parse_mode=ParseMode.HTML,
            reply_markup=build_product_details_keyboard(product),
        )


def register_product_browser_handlers(
    router: Router,
    api_gateway_client: ApiGatewayClient,
) -> None:
    async def show_product_page(
        callback: CallbackQuery,
        *,
        page_kind: str,
        offset: int,
        search: str | None = None,
    ) -> None:
        page = await get_products_or_show_error(
            callback,
            api_gateway_client,
            limit=PRODUCT_PAGE_SIZE + 1,
            offset=offset,
            is_active=False if page_kind == "archive" else None,
            search=search,
        )
        if page is None or callback.message is None:
            return
        title = "Архив товаров" if page_kind == "archive" else "Результаты поиска"
        await callback.answer()
        await edit_menu(
            callback.message,
            format_product_list(title, page[:PRODUCT_PAGE_SIZE]),
            parse_mode=ParseMode.HTML,
            reply_markup=build_products_keyboard(
                page[:PRODUCT_PAGE_SIZE],
                page_kind=page_kind,
                offset=offset,
                has_more=len(page) > PRODUCT_PAGE_SIZE,
            ),
        )

    @router.callback_query(F.data == "admin:products-list")
    async def list_recent_products(callback: CallbackQuery) -> None:
        products = await get_products_or_show_error(
            callback,
            api_gateway_client,
            limit=10,
            recent_first=True,
        )
        if products is None or callback.message is None:
            return
        await callback.answer()
        await edit_menu(
            callback.message,
            format_product_list("Последние 10 товаров", products),
            parse_mode=ParseMode.HTML,
            reply_markup=build_products_keyboard(products),
        )

    @router.callback_query(F.data == "admin:products-archive")
    async def list_archived_products(callback: CallbackQuery) -> None:
        await show_product_page(callback, page_kind="archive", offset=0)

    @router.callback_query(F.data.startswith("admin:p:page:"))
    async def open_product_page(callback: CallbackQuery, state: FSMContext) -> None:
        parts = (callback.data or "").split(":")
        if (
            len(parts) != 5
            or parts[3] not in {"archive", "search"}
            or not parts[4].isdecimal()
        ):
            await callback.answer("Некорректная страница", show_alert=True)
            return
        offset = int(parts[4])
        if offset > 100_000 or offset % PRODUCT_PAGE_SIZE:
            await callback.answer("Некорректная страница", show_alert=True)
            return
        search = None
        if parts[3] == "search":
            data = await state.get_data()
            search = data.get("product_search")
            if await state.get_state() != SearchProduct.results.state or not isinstance(
                search, str
            ):
                await callback.answer("Поиск истёк. Начните заново.", show_alert=True)
                return
        await show_product_page(
            callback, page_kind=parts[3], offset=offset, search=search
        )

    @router.callback_query(F.data == "admin:products-search")
    async def begin_product_search(
        callback: CallbackQuery,
        state: FSMContext,
    ) -> None:
        await state.clear()
        await state.set_state(SearchProduct.query)
        await callback.answer()
        if callback.message is not None:
            await edit_menu(
                callback.message,
                "<b>Поиск товара</b>\n\nОтправь часть названия товара.",
                parse_mode=ParseMode.HTML,
                reply_markup=InlineKeyboardMarkup(
                    inline_keyboard=[
                        [
                            InlineKeyboardButton(
                                text="✖️ Отменить", callback_data="admin:products"
                            )
                        ]
                    ]
                ),
            )

    @router.message(SearchProduct.query, F.text)
    async def search_products(message: Message, state: FSMContext) -> None:
        query = (message.text or "").strip().casefold()
        if not query:
            await message.answer("Введи хотя бы один символ для поиска.")
            return
        try:
            page = await api_gateway_client.list_products(
                limit=PRODUCT_PAGE_SIZE + 1, search=query
            )
        except ApiGatewayAuthenticationError:
            await message.answer("Ошибка авторизации API.")
            return
        except (ApiGatewayUnavailableError, ApiGatewayResponseError):
            await message.answer("Каталог временно недоступен. Повтори позже.")
            return

        await state.update_data(product_search=query)
        await state.set_state(SearchProduct.results)
        await send_menu(
            message,
            format_product_list("Результаты поиска", page[:PRODUCT_PAGE_SIZE]),
            parse_mode=ParseMode.HTML,
            reply_markup=build_products_keyboard(
                page[:PRODUCT_PAGE_SIZE],
                page_kind="search",
                has_more=len(page) > PRODUCT_PAGE_SIZE,
            ),
        )

    @router.callback_query(F.data.startswith("admin:p:o:"))
    async def open_product(callback: CallbackQuery) -> None:
        product_id = parse_product_id((callback.data or "").removeprefix("admin:p:o:"))
        if product_id is None:
            await callback.answer("Некорректный товар", show_alert=True)
            return
        await show_product_details(callback, api_gateway_client, product_id)

    @router.callback_query(F.data.startswith("admin:p:v:"))
    async def open_variant_page(callback: CallbackQuery) -> None:
        parts = (callback.data or "").split(":")
        if len(parts) != 5 or not parts[3].isdecimal():
            await callback.answer("Некорректная страница", show_alert=True)
            return
        offset = int(parts[3])
        product_id = parse_product_id(parts[4])
        if offset > 100_000 or offset % VARIANT_PAGE_SIZE or product_id is None:
            await callback.answer("Некорректная страница", show_alert=True)
            return
        await show_product_details(
            callback, api_gateway_client, product_id, variant_offset=offset
        )

    @router.callback_query(F.data.startswith("admin:p:t:"))
    async def begin_edit_product_title(
        callback: CallbackQuery,
        state: FSMContext,
    ) -> None:
        product_id = parse_product_id((callback.data or "").removeprefix("admin:p:t:"))
        if product_id is None:
            await callback.answer("Некорректный товар", show_alert=True)
            return
        await state.clear()
        await state.update_data(product_id=str(product_id))
        await state.set_state(EditProduct.title)
        await callback.answer()
        if callback.message is not None:
            await edit_menu(
                callback.message,
                "<b>Новое название</b>\nОтправь название до 256 символов.",
                parse_mode=ParseMode.HTML,
                reply_markup=build_edit_cancel_keyboard(product_id),
            )

    @router.message(EditProduct.title, F.text)
    async def save_product_title(message: Message, state: FSMContext) -> None:
        title = (message.text or "").strip()
        product_id = parse_product_id(
            str((await state.get_data()).get("product_id", ""))
        )
        if product_id is None:
            await state.clear()
            await message.answer("Черновик изменения потерян. Открой товар снова.")
            return
        if not title or len(title) > MAX_PRODUCT_TITLE_LENGTH:
            await message.answer("Название должно содержать от 1 до 256 символов.")
            return
        try:
            product = await api_gateway_client.update_product(product_id, title=title)
        except (
            ApiGatewayAuthenticationError,
            ApiGatewayUnavailableError,
            ApiGatewayResponseError,
        ):
            await message.answer("Не удалось обновить товар. Повтори позже.")
            return
        await state.clear()
        await send_menu(
            message,
            format_product_details(product),
            parse_mode=ParseMode.HTML,
            reply_markup=build_product_details_keyboard(product),
        )

    @router.callback_query(F.data.startswith("admin:p:d:"))
    async def begin_edit_product_description(
        callback: CallbackQuery,
        state: FSMContext,
    ) -> None:
        product_id = parse_product_id((callback.data or "").removeprefix("admin:p:d:"))
        if product_id is None:
            await callback.answer("Некорректный товар", show_alert=True)
            return
        await state.clear()
        await state.update_data(product_id=str(product_id))
        await state.set_state(EditProduct.description)
        await callback.answer()
        if callback.message is not None:
            await edit_menu(
                callback.message,
                "<b>Новое описание</b>\nОтправь текст до 5 000 символов или <code>-</code>, чтобы очистить поле.",
                parse_mode=ParseMode.HTML,
                reply_markup=build_edit_cancel_keyboard(product_id),
            )

    @router.message(EditProduct.description, F.text)
    async def save_product_description(message: Message, state: FSMContext) -> None:
        description = (message.text or "").strip()
        product_id = parse_product_id(
            str((await state.get_data()).get("product_id", ""))
        )
        if product_id is None:
            await state.clear()
            await message.answer("Черновик изменения потерян. Открой товар снова.")
            return
        if description == "-":
            description = None
        elif not description or len(description) > MAX_PRODUCT_DESCRIPTION_LENGTH:
            await message.answer(
                "Описание должно быть до 5 000 символов или знаком <code>-</code>.",
                parse_mode=ParseMode.HTML,
            )
            return
        try:
            product = await api_gateway_client.update_product(
                product_id,
                description=description,
                description_is_set=True,
            )
        except (
            ApiGatewayAuthenticationError,
            ApiGatewayUnavailableError,
            ApiGatewayResponseError,
        ):
            await message.answer("Не удалось обновить товар. Повтори позже.")
            return
        await state.clear()
        await send_menu(
            message,
            format_product_details(product),
            parse_mode=ParseMode.HTML,
            reply_markup=build_product_details_keyboard(product),
        )

    @router.callback_query(F.data.startswith("admin:p:c:"))
    async def cancel_product_edit(
        callback: CallbackQuery,
        state: FSMContext,
    ) -> None:
        state_name = await state.get_state()
        if state_name not in {EditProduct.title.state, EditProduct.description.state}:
            await callback.answer("Редактирование уже не выполняется", show_alert=True)
            return

        product_id = parse_product_id((callback.data or "").removeprefix("admin:p:c:"))
        if product_id is None:
            await callback.answer("Некорректный товар", show_alert=True)
            return

        await state.clear()
        await show_product_details(callback, api_gateway_client, product_id)

    @router.callback_query(F.data.startswith("admin:p:a:"))
    async def activate_product(callback: CallbackQuery) -> None:
        product_id = parse_product_id((callback.data or "").removeprefix("admin:p:a:"))
        if product_id is None:
            await callback.answer("Некорректный товар", show_alert=True)
            return
        await update_product_or_show_error(
            callback, api_gateway_client, product_id, is_active=True
        )

    @router.callback_query(F.data.startswith("admin:p:x:"))
    async def deactivate_product(callback: CallbackQuery) -> None:
        product_id = parse_product_id((callback.data or "").removeprefix("admin:p:x:"))
        if product_id is None:
            await callback.answer("Некорректный товар", show_alert=True)
            return
        await update_product_or_show_error(
            callback, api_gateway_client, product_id, is_active=False
        )

    @router.callback_query(F.data.startswith("admin:p:rc:"))
    async def confirm_archive_product(callback: CallbackQuery) -> None:
        product_id = parse_product_id((callback.data or "").removeprefix("admin:p:rc:"))
        if product_id is None:
            await callback.answer("Некорректный товар", show_alert=True)
            return
        try:
            await api_gateway_client.archive_product(product_id)
        except ApiGatewayAuthenticationError:
            await callback.answer("Ошибка авторизации API", show_alert=True)
            return
        except (ApiGatewayUnavailableError, ApiGatewayResponseError):
            await callback.answer("Не удалось архивировать товар", show_alert=True)
            return
        await callback.answer("Товар архивирован")
        if callback.message is not None:
            await edit_menu(
                callback.message,
                "<b>Товар архивирован</b>\nОн больше не будет виден покупателям, но останется в истории заказов.",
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

    @router.callback_query(F.data.startswith("admin:p:r:"))
    async def request_archive_product(callback: CallbackQuery) -> None:
        product_id = parse_product_id((callback.data or "").removeprefix("admin:p:r:"))
        if product_id is None:
            await callback.answer("Некорректный товар", show_alert=True)
            return
        await callback.answer()
        if callback.message is not None:
            await edit_menu(
                callback.message,
                "<b>Архивировать товар?</b>\n\nПокупатели перестанут видеть его в каталоге. История заказов сохранится.",
                parse_mode=ParseMode.HTML,
                reply_markup=build_archive_confirmation_keyboard(product_id),
            )
