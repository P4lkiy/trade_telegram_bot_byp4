from html import escape
from xml.etree.ElementTree import Element, SubElement, tostring

from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import (
    InlineKeyboardMarkup,
    InputRichMessage,
    Message,
    RichMessageButton,
)


def build_rich_message(
    text: str,
    *,
    reply_markup: InlineKeyboardMarkup | None = None,
    parse_mode: str | None = None,
) -> InputRichMessage:
    """Render existing menu actions inside the message, not as an inline keyboard."""
    if parse_mode not in (None, ParseMode.HTML):
        raise ValueError("Only plain text and HTML menus are supported")

    body = text if parse_mode == ParseMode.HTML else escape(text)
    parts = [f"<p>{body.replace(chr(10), '<br/>')}</p>"]
    for row in reply_markup.inline_keyboard if reply_markup is not None else []:
        if not 1 <= len(row) <= 8:
            raise ValueError("A rich button row must contain 1-8 buttons")
        element = Element("tg-button-row", {"align": "left"})
        for source in row:
            actions = {
                name: value
                for name, value in source.model_dump(exclude_none=True).items()
                if name not in {"text", "style", "icon_custom_emoji_id"}
            }
            if len(actions) != 1 or not set(actions) <= {
                "callback_data",
                "web_app",
                "url",
                "copy_text",
            }:
                raise ValueError("Unsupported rich menu button action")
            button = RichMessageButton(
                text=source.text, style=source.style or "primary", **actions
            )
            if button.style not in {"primary", "success", "danger", "link"}:
                raise ValueError("Unsupported rich menu button style")
            if button.callback_data is not None:
                if not 1 <= len(button.callback_data.encode("utf-8")) <= 64:
                    raise ValueError("Callback data must contain 1-64 bytes")
                attributes = {"type": "callback_data", "data": button.callback_data}
            elif button.web_app is not None:
                attributes = {"type": "web_app", "url": button.web_app.url}
            elif button.url is not None:
                attributes = {"type": "url", "url": button.url}
            else:
                attributes = {"type": "copy_text", "text": button.copy_text.text}
            if button.style == "link" and button.callback_data is None:
                raise ValueError("Link style is only supported for callback buttons")
            attributes["style"] = button.style
            SubElement(element, "tg-button", attributes).text = source.text
        parts.append(tostring(element, encoding="unicode", short_empty_elements=False))
    return InputRichMessage(html="".join(parts), skip_entity_detection=True)


async def send_menu(
    message: Message,
    text: str,
    *,
    reply_markup: InlineKeyboardMarkup | None = None,
    parse_mode: str | None = None,
) -> Message:
    return await message.answer_rich(
        rich_message=build_rich_message(
            text, reply_markup=reply_markup, parse_mode=parse_mode
        )
    )


async def edit_menu(
    message: Message,
    text: str,
    *,
    reply_markup: InlineKeyboardMarkup | None = None,
    parse_mode: str | None = None,
) -> Message | bool:
    try:
        return await message.edit_text(
            rich_message=build_rich_message(
                text, reply_markup=reply_markup, parse_mode=parse_mode
            ),
            parse_mode=None,
            # Remove the legacy inline keyboard when editing an older menu.
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[]),
        )
    except TelegramBadRequest as error:
        if "message is not modified" not in error.message.lower():
            raise
        return message
