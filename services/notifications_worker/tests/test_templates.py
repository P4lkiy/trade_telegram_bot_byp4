from uuid import uuid4

import pytest

from app.outbox import OutboxNotification
from app.templates import NotificationTemplateError, render_notification_text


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
