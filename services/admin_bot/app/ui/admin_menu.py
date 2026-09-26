from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

MAIN_MENU_TEXT = "<b>Панель администратора</b>\nВыберите раздел."


def build_main_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="📦 Заказы", callback_data="admin:orders"),
                InlineKeyboardButton(text="📚 Товары", callback_data="admin:products"),
            ],
            [
                InlineKeyboardButton(
                    text="🔑 Коды доступа", callback_data="admin:access-codes"
                ),
                InlineKeyboardButton(
                    text="🚚 Доставка", callback_data="admin:delivery"
                ),
            ],
            [
                InlineKeyboardButton(
                    text="📊 Аналитика", callback_data="admin:analytics"
                ),
                InlineKeyboardButton(
                    text="⚙️ Настройки", callback_data="admin:settings"
                ),
            ],
        ]
    )
