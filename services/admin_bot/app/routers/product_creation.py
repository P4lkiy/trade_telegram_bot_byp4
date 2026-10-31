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
    ApiGatewayAuthenticationError,
    ApiGatewayClient,
    ApiGatewayResponseError,
    ApiGatewayUnavailableError,
    CreatedProduct,
)
from app.clients.media_service import (
    MediaServiceAuthenticationError,
    MediaServiceClient,
    MediaServiceDeleteError,
    MediaServiceUnavailableError,
    MediaServiceUploadError,
)
from app.routers.product_variants import MAX_TITLE_LENGTH, build_admin_actor
from app.states.product_variants import CreateProduct
from app.ui.admin_menu import MAIN_MENU_TEXT, build_main_menu
from app.ui.rich_messages import edit_menu, send_menu

MAX_DESCRIPTION_LENGTH = 5_000
_SLUG_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def build_product_photo_keyboard(image_count: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=f"👁️ Предпросмотр ({image_count})",
                    callback_data="admin:product:preview",
                )
            ],
            [
                InlineKeyboardButton(
                    text="✖️ Отменить", callback_data="admin:product:cancel"
                )
            ],
        ]
    )


def build_product_confirmation_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ Создать товар",
                    callback_data="admin:product:confirm",
                    style="success",
                )
            ],
            [
                InlineKeyboardButton(
                    text="✖️ Отменить", callback_data="admin:product:cancel"
                )
            ],
        ]
    )


def build_product_preview(draft: dict[str, object]) -> str:
    images = draft["images"]
    if not isinstance(images, list):
        raise TypeError("Product draft images must be a list")

    description = draft.get("description")
    description_text = "не указано" if description is None else str(description)
    if len(description_text) > 1_500:
        description_text = description_text[:1_500] + "…"
    return (
        "<b>Проверь товар</b>\n\n"
        f"Название: {html.quote(str(draft['title']))}\n"
        f"Slug: {html.code(str(draft['slug']))}\n"
        f"Описание: {html.quote(description_text)}\n"
        f"Фотографий: {len(images)}"
    )


async def edit_product_message(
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


def register_product_creation_handlers(
    router: Router,
    api_gateway_client: ApiGatewayClient,
    media_service_client: MediaServiceClient,
    max_images: int,
    max_image_bytes: int,
) -> None:
    @router.callback_query(F.data == "admin:products-create")
    async def begin_product_creation(
        callback: CallbackQuery,
        state: FSMContext,
    ) -> None:
        await state.clear()
        await state.update_data(draft_id=str(uuid4()), images=[])
        await state.set_state(CreateProduct.title)
        await edit_product_message(
            callback,
            "<b>Название товара</b>\nНапример: The Great Gatsby. До 256 символов.",
            InlineKeyboardMarkup(
                inline_keyboard=[
                    [
                        InlineKeyboardButton(
                            text="✖️ Отменить", callback_data="admin:product:cancel"
                        )
                    ]
                ]
            ),
        )

    @router.message(CreateProduct.title, F.text)
    async def receive_product_title(message: Message, state: FSMContext) -> None:
        title = (message.text or "").strip()
        if not title or len(title) > MAX_TITLE_LENGTH:
            await message.answer("Название должно содержать от 1 до 256 символов.")
            return

        await state.update_data(title=title)
        await state.set_state(CreateProduct.slug)
        await message.answer(
            "<b>Slug</b>\nТехнический адрес товара: только a-z, цифры и дефисы. Например: <code>the-great-gatsby</code>.",
            parse_mode=ParseMode.HTML,
        )

    @router.message(CreateProduct.slug, F.text)
    async def receive_product_slug(message: Message, state: FSMContext) -> None:
        slug = (message.text or "").strip().lower()
        if len(slug) > 128 or not _SLUG_PATTERN.fullmatch(slug):
            await message.answer(
                "Slug должен содержать строчные латинские буквы, цифры и одиночные дефисы.",
            )
            return

        await state.update_data(slug=slug)
        await state.set_state(CreateProduct.description)
        await message.answer(
            "<b>Описание</b>\nОтправь описание до 5 000 символов или <code>-</code>, чтобы оставить пустым.",
            parse_mode=ParseMode.HTML,
        )

    @router.message(CreateProduct.description, F.text)
    async def receive_product_description(
        message: Message,
        state: FSMContext,
    ) -> None:
        description = (message.text or "").strip()
        if description == "-":
            description = None
        elif not description or len(description) > MAX_DESCRIPTION_LENGTH:
            await message.answer(
                "Описание должно содержать от 1 до 5 000 символов или знак <code>-</code>.",
                parse_mode=ParseMode.HTML,
            )
            return

        await state.update_data(description=description)
        await state.set_state(CreateProduct.photos)
        await send_menu(
            message,
            "<b>Фотографии товара</b>\nОтправь до "
            f"{max_images} фотографий как обычные фото Telegram. Затем нажми «Предпросмотр».",
            parse_mode=ParseMode.HTML,
            reply_markup=build_product_photo_keyboard(0),
        )

    @router.message(CreateProduct.photos, F.photo)
    async def receive_product_photo(message: Message, state: FSMContext) -> None:
        photo = message.photo[-1]
        if photo.file_size is not None and photo.file_size > max_image_bytes:
            await message.answer("Фотография слишком большая.")
            return

        draft = await state.get_data()
        images = draft.get("images", [])
        if not isinstance(images, list):
            await state.clear()
            await message.answer("Черновик повреждён. Начни создание товара заново.")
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
            reply_markup=build_product_photo_keyboard(len(images)),
        )

    @router.callback_query(CreateProduct.photos, F.data == "admin:product:preview")
    async def preview_product(callback: CallbackQuery, state: FSMContext) -> None:
        draft = await state.get_data()
        images = draft.get("images", [])
        if not isinstance(images, list) or not images:
            await callback.answer("Добавь хотя бы одну фотографию", show_alert=True)
            return

        try:
            preview = build_product_preview(draft)
        except (KeyError, TypeError):
            await state.clear()
            await callback.answer("Черновик повреждён", show_alert=True)
            return

        await state.set_state(CreateProduct.confirmation)
        await edit_product_message(
            callback,
            preview,
            build_product_confirmation_keyboard(),
        )

    @router.callback_query(
        CreateProduct.confirmation,
        F.data == "admin:product:confirm",
    )
    async def confirm_product(
        callback: CallbackQuery,
        state: FSMContext,
        bot: Bot,
    ) -> None:
        admin_user = callback.from_user
        if admin_user is None or callback.message is None:
            return

        draft = await state.get_data()
        if draft.get("submitting"):
            await callback.answer("Товар уже создаётся", show_alert=True)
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

            created_product = await api_gateway_client.create_product(
                admin=build_admin_actor(admin_user),
                slug=str(draft["slug"]),
                title=str(draft["title"]),
                description=(
                    str(draft["description"])
                    if draft["description"] is not None
                    else None
                ),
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
                reply_markup=build_product_confirmation_keyboard(),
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
                existing = await api_gateway_client.get_product_by_slug(
                    str(draft["slug"])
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
                and existing.title == draft["title"]
                and existing.description == draft["description"]
                and tuple(image.image_url for image in existing.images)
                == tuple(image_urls)
            ):
                created_product = CreatedProduct(
                    id=existing.id,
                    slug=existing.slug,
                    title=existing.title,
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
                    "Не удалось подтвердить создание товара. Проверь каталог и повтори попытку.",
                    reply_markup=build_product_confirmation_keyboard(),
                )
                return
        except (ValueError, TypeError):
            await state.update_data(submitting=False)
            await edit_menu(
                callback.message,
                "Не удалось создать товар. Проверь данные и попробуй ещё раз.",
                reply_markup=build_product_confirmation_keyboard(),
            )
            return

        await state.clear()
        await edit_menu(
            callback.message,
            "<b>Товар создан</b>\n\n"
            f"{html.quote(created_product.title)}\n"
            f"Slug: {html.code(created_product.slug)}\n"
            f"Фотографий: {len(created_product.image_urls)}\n\n"
            "Теперь можно добавить к нему вариант.\n\n"
            f"{MAIN_MENU_TEXT}",
            parse_mode=ParseMode.HTML,
            reply_markup=build_main_menu(),
        )

    @router.callback_query(F.data == "admin:product:cancel")
    async def cancel_product_creation(
        callback: CallbackQuery,
        state: FSMContext,
    ) -> None:
        await state.clear()
        await edit_product_message(
            callback,
            "Создание товара отменено.",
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
