import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from xml.etree.ElementTree import fromstring

import pytest
from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.methods import AnswerCallbackQuery, EditMessageText, GetMe, SendRichMessage
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    Update,
    User,
    WebAppInfo,
)

from app.ui.rich_messages import build_rich_message, edit_menu, send_menu


class RecordingSession(BaseSession):
    def __init__(self):
        super().__init__()
        self.requests = []

    async def close(self):
        pass

    async def stream_content(self, *args, **kwargs):
        yield b""

    async def make_request(self, bot, method, timeout=None):
        self.requests.append(method)
        if isinstance(method, GetMe):
            return User(id=777, is_bot=True, first_name="Test", username="test_bot")
        if isinstance(method, AnswerCallbackQuery):
            return True
        return Message(
            message_id=42,
            date=datetime.now(UTC),
            chat={"id": 123, "type": "private"},
            from_user=User(id=777, is_bot=True, first_name="Test"),
        ).as_(bot)


def markup(*buttons):
    return InlineKeyboardMarkup(inline_keyboard=[list(buttons)])


def document(rich_message):
    return fromstring("<menu>" + rich_message.html + "</menu>")


def test_rich_content_preserves_formatting_and_callback_bytes():
    callback = 'admin:open:"<&'
    rich = build_rich_message(
        "<b>Menu</b>\n<code>A&amp;B</code>",
        parse_mode=ParseMode.HTML,
        reply_markup=markup(
            InlineKeyboardButton(
                text='<Not markup & "button">', callback_data=callback, style="success"
            )
        ),
    )
    root = document(rich)
    assert root.find("p/b").text == "Menu"
    assert root.find("p/code").text == "A&B"
    button = root.find("tg-button-row/tg-button")
    assert button.text == '<Not markup & "button">'
    assert button.attrib == {
        "type": "callback_data",
        "data": callback,
        "style": "success",
    }
    assert rich.skip_entity_detection is True
    assert rich.blocks is None and rich.markdown is None


def test_plain_text_cannot_inject_rich_buttons():
    text = '<tg-button type="callback_data" data="attack">click</tg-button>'
    root = document(build_rich_message(text))
    assert root.find("p").text == text
    assert not list(root.iter("tg-button"))


def test_web_app_and_url_keep_their_exact_addresses():
    url = 'https://miniapp.example.com/?a=1&b="value"'
    rich = build_rich_message(
        "Open",
        reply_markup=markup(
            InlineKeyboardButton(text="Shop", web_app=WebAppInfo(url=url)),
            InlineKeyboardButton(text="Support", url="https://t.me/example"),
        ),
    )
    buttons = list(document(rich).iter("tg-button"))
    assert buttons[0].attrib == {"type": "web_app", "url": url, "style": "primary"}
    assert buttons[1].attrib["url"] == "https://t.me/example"


@pytest.mark.parametrize("callback", ["", "a" * 65, "я" * 33])
def test_callback_limit_counts_utf8_bytes(callback):
    with pytest.raises(ValueError, match="1-64 bytes"):
        build_rich_message(
            "Menu",
            reply_markup=markup(
                InlineKeyboardButton(text="Action", callback_data=callback)
            ),
        )


def test_maximum_callback_and_eight_buttons_are_supported():
    rich = build_rich_message(
        "Menu",
        reply_markup=markup(
            *[
                InlineKeyboardButton(text=str(index), callback_data="я" * 32)
                for index in range(8)
            ]
        ),
    )
    assert len(list(document(rich).iter("tg-button"))) == 8


@pytest.mark.parametrize("count", [0, 9])
def test_invalid_row_is_rejected_instead_of_truncated(count):
    with pytest.raises(ValueError, match="1-8"):
        build_rich_message(
            "Menu",
            reply_markup=markup(
                *[
                    InlineKeyboardButton(text=str(index), callback_data="open")
                    for index in range(count)
                ]
            ),
        )


def test_unsupported_and_ambiguous_actions_are_not_silently_lost():
    for button in (
        InlineKeyboardButton(text="Buy", pay=True),
        InlineKeyboardButton(
            text="Open", url="https://example.com", callback_data="open"
        ),
    ):
        with pytest.raises(ValueError, match="Unsupported"):
            build_rich_message("Menu", reply_markup=markup(button))


def test_link_style_is_only_allowed_for_callbacks():
    with pytest.raises(ValueError, match="Link style"):
        build_rich_message(
            "Menu",
            reply_markup=markup(
                InlineKeyboardButton(
                    text="Shop", url="https://example.com", style="link"
                )
            ),
        )


def test_other_parse_modes_are_rejected():
    with pytest.raises(ValueError, match="plain text and HTML"):
        build_rich_message("Menu", parse_mode=ParseMode.MARKDOWN_V2)


def test_aiogram_sends_native_rich_method_and_edits_the_same_message():
    async def scenario():
        session = RecordingSession()
        async with Bot(token="777:" + "a" * 35, session=session) as bot:
            message = Message(
                message_id=41,
                date=datetime.now(UTC),
                chat={"id": 123, "type": "private"},
                message_thread_id=9,
                is_topic_message=True,
            ).as_(bot)
            keyboard = markup(InlineKeyboardButton(text="Next", callback_data="next"))
            await send_menu(message, "Hello", reply_markup=keyboard)
            await edit_menu(message, "Updated", reply_markup=keyboard)
        sent, edited = session.requests
        assert isinstance(sent, SendRichMessage)
        assert sent.chat_id == 123
        assert sent.rich_message.html.startswith("<p>Hello</p>")
        assert sent.message_thread_id == 9
        assert sent.reply_markup is None
        assert isinstance(edited, EditMessageText)
        assert edited.chat_id == 123 and edited.message_id == 41
        assert edited.text is None and edited.parse_mode is None
        assert edited.reply_markup.inline_keyboard == []
        assert edited.rich_message.html.startswith("<p>Updated</p>")

    asyncio.run(scenario())


def test_repeated_callback_edit_is_harmless_but_other_failures_propagate():
    async def scenario():
        method = EditMessageText(chat_id=123, message_id=41, text="Menu")
        message = SimpleNamespace(edit_text=AsyncMock())
        message.edit_text.side_effect = TelegramBadRequest(
            method=method, message="Bad Request: message is not modified"
        )
        assert await edit_menu(message, "Menu") is message
        for error in (
            TelegramBadRequest(method=method, message="Bad Request: invalid content"),
            TelegramForbiddenError(method=method, message="Forbidden"),
        ):
            message.edit_text.side_effect = error
            with pytest.raises(type(error)):
                await edit_menu(message, "Menu")

    asyncio.run(scenario())


def test_incoming_rich_text_buttons_do_not_break_update_decoding():
    update = Update.model_validate(
        {
            "update_id": 1,
            "callback_query": {
                "id": "query",
                "from": {"id": 123, "is_bot": False, "first_name": "Test"},
                "chat_instance": "instance",
                "data": "next",
                "message": {
                    "message_id": 41,
                    "date": 1,
                    "chat": {"id": 123, "type": "private"},
                    "rich_message": {
                        "blocks": [
                            {
                                "type": "paragraph",
                                "text": [
                                    "Hello ",
                                    {
                                        "type": "button",
                                        "button": {
                                            "text": "Next",
                                            "style": "primary",
                                            "callback_data": "next",
                                        },
                                    },
                                ],
                            },
                            {
                                "type": "buttons",
                                "buttons": [{"text": "Next", "callback_data": "next"}],
                            },
                        ]
                    },
                },
            },
        }
    )
    message = update.callback_query.message
    assert isinstance(message, Message)
    assert message.rich_message.blocks[0].text[1].button.callback_data == "next"
    assert message.rich_message.blocks[1].buttons[0].callback_data == "next"


def user_message(text="/start", user_id=123):
    return {
        "message_id": 41,
        "date": 1,
        "chat": {"id": user_id, "type": "private"},
        "from": {"id": user_id, "is_bot": False, "first_name": "Test"},
        "text": text,
        "entities": (
            [{"type": "bot_command", "offset": 0, "length": len(text)}]
            if text.startswith("/")
            else []
        ),
    }


def callback_update(data, *, rich=False, user_id=123):
    message = {
        "message_id": 42,
        "date": 1,
        "chat": {"id": user_id, "type": "private"},
        "from": {"id": 777, "is_bot": True, "first_name": "Test"},
    }
    if rich:
        message["rich_message"] = {
            "blocks": [
                {
                    "type": "paragraph",
                    "text": [
                        "Action ",
                        {
                            "type": "button",
                            "button": {"text": "Open", "callback_data": data},
                        },
                    ],
                }
            ]
        }
    else:
        message["text"] = "Old menu"
        message["reply_markup"] = {
            "inline_keyboard": [[{"text": "Open", "callback_data": data}]]
        }
    return Update.model_validate(
        {
            "update_id": 2,
            "callback_query": {
                "id": "callback",
                "chat_instance": "private",
                "from": {"id": user_id, "is_bot": False, "first_name": "Test"},
                "data": data,
                "message": message,
            },
        }
    )


def admin_dispatcher(api):
    from aiogram import Dispatcher

    from app.routers.admin import create_admin_router

    dispatcher = Dispatcher()
    dispatcher.include_router(
        create_admin_router(
            allowed_user_ids=frozenset({123}),
            api_gateway_client=api,
            media_service_client=AsyncMock(),
            media_max_images_per_variant=8,
            media_max_image_bytes=8 * 1024 * 1024,
        )
    )
    return dispatcher


def test_main_menu_and_legacy_section_button_use_rich_transport():
    async def scenario():
        api = AsyncMock()
        dispatcher = admin_dispatcher(api)
        session = RecordingSession()
        async with Bot(token="777:" + "a" * 35, session=session) as bot:
            try:
                await dispatcher.feed_update(
                    bot,
                    Update.model_validate({"update_id": 1, "message": user_message()}),
                )
                sent = next(
                    m for m in session.requests if isinstance(m, SendRichMessage)
                )
                actions = [
                    b.attrib["data"]
                    for b in document(sent.rich_message).iter("tg-button")
                ]
                assert actions == [
                    "admin:orders",
                    "admin:products",
                    "admin:access-codes",
                    "admin:delivery",
                    "admin:analytics",
                    "admin:settings",
                ]
                await dispatcher.feed_update(bot, callback_update("admin:products"))
                edited = next(
                    m for m in session.requests if isinstance(m, EditMessageText)
                )
                assert edited.message_id == 42
                assert edited.reply_markup.inline_keyboard == []
                assert "admin:products-create" in edited.rich_message.html
            finally:
                await dispatcher.storage.close()
        api.update_product.assert_not_awaited()

    asyncio.run(scenario())


def test_persisted_creation_state_continues_and_rich_cancel_clears_it():
    async def scenario():
        from app.states.product_variants import CreateProduct

        dispatcher = admin_dispatcher(AsyncMock())
        session = RecordingSession()
        async with Bot(token="777:" + "a" * 35, session=session) as bot:
            try:
                state = dispatcher.fsm.get_context(bot=bot, chat_id=123, user_id=123)
                # Same state/data strings as an existing Redis draft before the upgrade.
                await state.set_state("CreateProduct:title")
                await state.set_data({"draft_marker": "preserved"})
                await dispatcher.feed_update(
                    bot,
                    Update.model_validate(
                        {"update_id": 1, "message": user_message("A new book")}
                    ),
                )
                assert await state.get_state() == CreateProduct.slug.state
                assert await state.get_data() == {
                    "draft_marker": "preserved",
                    "title": "A new book",
                }
                await dispatcher.feed_update(
                    bot, callback_update("admin:product:cancel", rich=True)
                )
                assert await state.get_state() is None
                assert await state.get_data() == {}
                edited = next(
                    m for m in session.requests if isinstance(m, EditMessageText)
                )
                assert "Создание товара отменено" in edited.rich_message.html
                assert "admin:main" in edited.rich_message.html
            finally:
                await dispatcher.storage.close()

    asyncio.run(scenario())


def test_rich_and_legacy_menus_still_reject_unauthorized_admins():
    async def scenario():
        api = AsyncMock()
        dispatcher = admin_dispatcher(api)
        session = RecordingSession()
        async with Bot(token="777:" + "a" * 35, session=session) as bot:
            try:
                await dispatcher.feed_update(
                    bot,
                    Update.model_validate(
                        {"update_id": 1, "message": user_message(user_id=999)}
                    ),
                )
                for rich in (False, True):
                    await dispatcher.feed_update(
                        bot, callback_update("admin:products", rich=rich, user_id=999)
                    )
                assert session.requests == []
                api.create_access_code.assert_not_awaited()
            finally:
                await dispatcher.storage.close()

    asyncio.run(scenario())


def test_all_static_menu_actions_survive_rendering():
    from app.routers.admin import MENU_SCREENS, get_menu_screen

    for section in ("main", *MENU_SCREENS):
        text, keyboard = get_menu_screen(section)
        rich = build_rich_message(
            text, parse_mode=ParseMode.HTML, reply_markup=keyboard
        )
        rendered = [b.attrib["data"] for b in document(rich).iter("tg-button")]
        expected = [b.callback_data for row in keyboard.inline_keyboard for b in row]
        assert rendered == expected
