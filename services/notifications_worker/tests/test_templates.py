from uuid import uuid4

import pytest

from app.outbox import OutboxNotification
from app.templates import (
    NotificationTemplateError,
    build_notification_reply_markup,
    render_notification_text,
)


def test_render_notification_text_uses_short_order_reference() -> None:
    order_id = uuid4()
    notification = OutboxNotification(
        id=uuid4(),
        lease_id=uuid4(),
        event_type="order_accepted",
        recipient_bot="customer",
        recipient_telegram_user_id=123,
        payload={"order_id": str(order_id)},
        attempt_count=1,
    )

    assert render_notification_text(notification) == (
        f"Заказ #{order_id.hex[:8].upper()} принят в обработку."
    )


def test_render_notification_text_rejects_unknown_event() -> None:
    notification = OutboxNotification(
        id=uuid4(),
        lease_id=uuid4(),
        event_type="unknown",
        recipient_bot="customer",
        recipient_telegram_user_id=123,
        payload={"order_id": str(uuid4())},
        attempt_count=1,
    )

    with pytest.raises(NotificationTemplateError, match="Unsupported"):
        render_notification_text(notification)


def test_admin_new_order_notification_has_open_order_button() -> None:
    order_id = uuid4()
    notification = OutboxNotification(
        id=uuid4(),
        lease_id=uuid4(),
        event_type="order_pending_review",
        recipient_bot="admin",
        recipient_telegram_user_id=123,
        payload={"order_id": str(order_id)},
        attempt_count=1,
    )

    assert build_notification_reply_markup(notification) == {
        "inline_keyboard": [
            [
                {
                    "text": "📦 Открыть заказ",
                    "callback_data": f"admin:order:{order_id}",
                }
            ]
        ]
    }


def test_customer_notification_has_no_admin_button() -> None:
    notification = OutboxNotification(
        id=uuid4(),
        lease_id=uuid4(),
        event_type="order_accepted",
        recipient_bot="customer",
        recipient_telegram_user_id=123,
        payload={"order_id": str(uuid4())},
        attempt_count=1,
    )

    assert build_notification_reply_markup(notification) is None
