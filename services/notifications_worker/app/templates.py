from uuid import UUID

from app.outbox import OutboxNotification


class NotificationTemplateError(ValueError):
    pass


def render_notification_text(notification: OutboxNotification) -> str:
    order_reference = build_order_reference(notification.payload)

    match notification.event_type, notification.recipient_bot:
        case "order_pending_review", "admin":
            return f"Новый заказ {order_reference} ожидает рассмотрения."
        case "order_accepted", "customer":
            return f"Заказ {order_reference} принят в обработку."
        case "order_paid", "customer":
            return f"Оплата заказа {order_reference} подтверждена."
        case "order_canceled", "customer":
            return f"Заказ {order_reference} отменен."
        case "delivery_ready", "customer":
            return f"Заказ {order_reference} готов к выдаче."
        case "delivery_shipped", "customer":
            return f"Заказ {order_reference} передан в доставку."
        case "delivery_delivered", "customer":
            return f"Заказ {order_reference} доставлен."
        case "order_expired", "customer":
            return f"Время подтверждения заказа {order_reference} истекло."
        case _:
            raise NotificationTemplateError("Unsupported notification event")


def build_notification_reply_markup(
    notification: OutboxNotification,
) -> dict[str, object] | None:
    if (
        notification.event_type == "order_pending_review"
        and notification.recipient_bot == "admin"
    ):
        order_id = parse_order_id(notification.payload)
        return {
            "inline_keyboard": [
                [
                    {
                        "text": "📦 Открыть заказ",
                        "callback_data": f"admin:order:{order_id}",
                    }
                ]
            ]
        }

    return None


def build_order_reference(payload: dict[str, object]) -> str:
    order_id = parse_order_id(payload)
    return f"#{order_id.hex[:8].upper()}"


def parse_order_id(payload: dict[str, object]) -> UUID:
    raw_order_id = payload.get("order_id")
    if not isinstance(raw_order_id, str):
        raise NotificationTemplateError("Notification order_id is missing")

    try:
        order_id = UUID(raw_order_id)
    except ValueError as error:
        raise NotificationTemplateError("Notification order_id is invalid") from error

    return order_id
