from collections.abc import Mapping

from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.filters import CommandStart
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    MenuButtonWebApp,
    Message,
    WebAppInfo,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.clients.api_gateway import (
    ApiGatewayClient,
    ApiGatewayError,
    CustomerTelegramUser,
)
from app.ui.rich_messages import edit_menu, send_menu

LANGUAGE_LABELS: Mapping[str, str] = {
    "ru": "Русский",
    "uk": "Українська",
    "en": "English",
    "de": "Deutsch",
}
LANGUAGE_CALLBACK_PREFIX = "language:"
STORE_BUTTON_LABELS: Mapping[str, str] = {
    "ru": "Открыть магазин",
    "uk": "Відкрити магазин",
    "en": "Open shop",
    "de": "Shop öffnen",
}
LANGUAGE_SAVED_TEXT: Mapping[str, str] = {
    "ru": "Язык сохранён. Теперь можно открыть магазин.",
    "uk": "Мову збережено. Тепер можна відкрити магазин.",
    "en": "Language saved. You can now open the shop.",
    "de": "Sprache gespeichert. Du kannst den Shop jetzt öffnen.",
}
DEFAULT_STORE_MENU_LABEL = "Open shop"


def create_start_router(
    api_client: ApiGatewayClient,
    miniapp_url: str,
) -> Router:
    router = Router(name="customer-start")
    router.message.filter(F.chat.type == ChatType.PRIVATE)
    router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)

    @router.message(CommandStart())
    async def handle_start(message: Message) -> None:
        await send_menu(
            message,
            "Choose your language / Оберіть мову / Выберите язык / Sprache wählen",
            reply_markup=build_language_keyboard(),
        )

    @router.callback_query(F.data.startswith(LANGUAGE_CALLBACK_PREFIX))
    async def handle_language(callback: CallbackQuery) -> None:
        language = callback.data.removeprefix(LANGUAGE_CALLBACK_PREFIX)
        if language not in LANGUAGE_LABELS:
            await callback.answer("Unsupported language", show_alert=True)
            return

        try:
            await api_client.set_preferred_language(
                user=CustomerTelegramUser(
                    telegram_user_id=callback.from_user.id,
                    telegram_username=callback.from_user.username,
                    first_name=callback.from_user.first_name,
                    last_name=callback.from_user.last_name,
                    language_code=callback.from_user.language_code,
                ),
                preferred_language=language,
            )
        except ApiGatewayError:
            await callback.answer("Service is temporarily unavailable", show_alert=True)
            return

        if isinstance(callback.message, Message):
            await edit_menu(
                callback.message,
                LANGUAGE_SAVED_TEXT[language],
                reply_markup=build_open_store_keyboard(
                    label=STORE_BUTTON_LABELS[language],
                    miniapp_url=miniapp_url,
                ),
            )
        await callback.answer()

    return router


def build_language_keyboard():
    builder = InlineKeyboardBuilder()
    for code, label in LANGUAGE_LABELS.items():
        builder.button(text=label, callback_data=f"{LANGUAGE_CALLBACK_PREFIX}{code}")
    builder.adjust(2)
    return builder.as_markup()


def build_open_store_keyboard(label: str, miniapp_url: str):
    return InlineKeyboardBuilder(
        markup=[
            [
                InlineKeyboardButton(
                    text=label,
                    style="success",
                    web_app=WebAppInfo(url=miniapp_url),
                )
            ]
        ]
    ).as_markup()


def build_store_menu_button(miniapp_url: str) -> MenuButtonWebApp:
    return MenuButtonWebApp(
        text=DEFAULT_STORE_MENU_LABEL,
        web_app=WebAppInfo(url=miniapp_url),
    )
