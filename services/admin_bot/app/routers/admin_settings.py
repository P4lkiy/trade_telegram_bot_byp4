from aiogram import F, Router, html
from aiogram.enums import ParseMode
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    User,
)

from app.clients.api_gateway import (
    AdminActor,
    AdminProfile,
    ApiGatewayAuthenticationError,
    ApiGatewayClient,
    ApiGatewayResponseError,
    ApiGatewayUnavailableError,
)
from app.ui.rich_messages import edit_menu


def build_actor(user: User) -> AdminActor:
    return AdminActor(
        telegram_user_id=user.id,
        telegram_username=user.username,
        first_name=user.first_name,
        last_name=user.last_name,
        language_code=user.language_code,
    )


def settings_keyboard(
    profile: AdminProfile, *, show_toggle: bool
) -> InlineKeyboardMarkup:
    rows = []
    if show_toggle:
        enabled = profile.admin_order_notifications_enabled
        rows.append(
            [
                InlineKeyboardButton(
                    text="🔕 Отключить" if enabled else "🔔 Включить",
                    callback_data=f"admin:settings:notify:{int(not enabled)}",
                )
            ]
        )
    rows.extend(
        [
            [
                InlineKeyboardButton(
                    text="⬅️ К настройкам", callback_data="admin:settings"
                )
            ],
            [InlineKeyboardButton(text="🏠 Главное меню", callback_data="admin:main")],
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def format_profile(profile: AdminProfile) -> str:
    name = (
        " ".join(filter(None, (profile.first_name, profile.last_name))) or "не указано"
    )
    username = (
        f"@{html.quote(profile.telegram_username)}"
        if profile.telegram_username
        else "не указан"
    )
    return (
        "<b>Профиль администратора</b>\n\n"
        f"Имя: {html.quote(name)}\n"
        f"Username: {username}\n"
        f"Telegram ID: {profile.telegram_user_id}\n"
        "Доступ: разрешён для этого Telegram ID"
    )


def format_notifications(profile: AdminProfile) -> str:
    status = "включены" if profile.admin_order_notifications_enabled else "выключены"
    return (
        "<b>Уведомления администратора</b>\n\n"
        f"Новые заказы: {status}.\n"
        "Изменение не отменяет сообщения, уже поставленные в очередь."
    )


def register_admin_settings_handlers(
    router: Router, api_client: ApiGatewayClient
) -> None:
    @router.callback_query(
        F.data.in_({"admin:settings-profile", "admin:settings-notifications"})
    )
    async def open_admin_settings(callback: CallbackQuery) -> None:
        if callback.from_user is None:
            return
        try:
            profile = await api_client.get_admin_profile(
                build_actor(callback.from_user)
            )
        except ApiGatewayAuthenticationError:
            await callback.answer("Ошибка авторизации API", show_alert=True)
            return
        except (ApiGatewayUnavailableError, ApiGatewayResponseError):
            await callback.answer("Настройки временно недоступны", show_alert=True)
            return
        notifications = callback.data == "admin:settings-notifications"
        await callback.answer()
        if callback.message is not None:
            await edit_menu(
                callback.message,
                format_notifications(profile)
                if notifications
                else format_profile(profile),
                parse_mode=ParseMode.HTML,
                reply_markup=settings_keyboard(profile, show_toggle=notifications),
            )

    @router.callback_query(
        F.data.in_({"admin:settings:notify:0", "admin:settings:notify:1"})
    )
    async def toggle_admin_notifications(callback: CallbackQuery) -> None:
        if callback.from_user is None:
            return
        enabled = callback.data == "admin:settings:notify:1"
        try:
            profile = await api_client.set_admin_notifications(
                build_actor(callback.from_user), enabled=enabled
            )
        except ApiGatewayAuthenticationError:
            await callback.answer("Ошибка авторизации API", show_alert=True)
            return
        except (ApiGatewayUnavailableError, ApiGatewayResponseError):
            await callback.answer("Не удалось сохранить настройку", show_alert=True)
            return
        await callback.answer("Настройка сохранена")
        if callback.message is not None:
            await edit_menu(
                callback.message,
                format_notifications(profile),
                parse_mode=ParseMode.HTML,
                reply_markup=settings_keyboard(profile, show_toggle=True),
            )
