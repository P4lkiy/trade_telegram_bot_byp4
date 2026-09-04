import argparse
import asyncio
from datetime import UTC, datetime

from app.db.session import async_session_factory, engine
from app.db.models.notification import NotificationEventType
from app.services.order_expiration import expire_pending_orders
from app.services.order_notifications import enqueue_customer_order_notification


def positive_int(value: str) -> int:
    parsed_value = int(value)
    if parsed_value <= 0:
        raise argparse.ArgumentTypeError("must be a positive integer")

    return parsed_value


async def expire_orders(batch_size: int) -> int:
    expired_orders_count = 0

    try:
        while True:
            async with async_session_factory() as session:
                expired_orders = await expire_pending_orders(
                    session=session,
                    now=datetime.now(UTC),
                    limit=batch_size,
                )
                for order in expired_orders:
                    await enqueue_customer_order_notification(
                        session=session,
                        order=order,
                        event_type=NotificationEventType.ORDER_EXPIRED,
                    )
                await session.commit()

            expired_orders_count += len(expired_orders)
            if len(expired_orders) < batch_size:
                return expired_orders_count
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Expire unpaid orders and release their reserved inventory.",
    )
    parser.add_argument(
        "--batch-size",
        type=positive_int,
        default=100,
        help="Maximum number of orders to process per transaction.",
    )
    args = parser.parse_args()

    expired_orders_count = asyncio.run(expire_orders(args.batch_size))
    print(f"Expired orders: {expired_orders_count}")


if __name__ == "__main__":
    main()
