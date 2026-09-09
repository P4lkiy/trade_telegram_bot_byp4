from app.handlers.start import (
    DEFAULT_STORE_MENU_LABEL,
    build_open_store_keyboard,
    build_store_menu_button,
)

MINIAPP_URL = "https://miniapp.example.com"


def test_open_store_keyboard_uses_configured_miniapp_url() -> None:
    keyboard = build_open_store_keyboard("Open shop", MINIAPP_URL)
    button = keyboard.inline_keyboard[0][0]

    assert button.web_app is not None
    assert button.web_app.url == MINIAPP_URL


def test_store_menu_button_uses_configured_miniapp_url() -> None:
    menu_button = build_store_menu_button(MINIAPP_URL)

    assert menu_button.text == DEFAULT_STORE_MENU_LABEL
    assert menu_button.web_app.url == MINIAPP_URL
