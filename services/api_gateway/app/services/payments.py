from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.order import Order, OrderItem, OrderStatus
from app.db.models.payment import Payment, PaymentStatus
from app.db.models.product import ProductVariant
from app.payment_providers.base import PaymentProvider, ProviderPaymentCreateRequest


class OrderPaymentUnavailableError(ValueError):
    pass


class PaymentWebhookNotFoundError(ValueError):
    pass


class PaymentWebhookValidationError(ValueError):
    pass


class PaymentWebhookOrderUnavailableError(ValueError):
    pass


class PaymentReservationIntegrityError(RuntimeError):
    pass


@dataclass(frozen=True)
class CreatePaymentResult:
    payment: Payment
    is_reused_payment: bool


@dataclass(frozen=True)
class PaymentWebhookResult:
    payment: Payment
    order: Order
    is_duplicate: bool


async def create_payment(
    session: AsyncSession,
    user_id: UUID,
    order_id: UUID,
    idempotency_key: UUID,
    provider: PaymentProvider,
    now: datetime,
) -> CreatePaymentResult:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")

    order_statement = (
        select(Order)
        .where(
            Order.id == order_id,
            Order.user_id == user_id,
        )
        .with_for_update()
    )
    order = (await session.scalars(order_statement)).one_or_none()

    if order is None:
        raise OrderPaymentUnavailableError("Order is unavailable for payment")

    existing_payment_statement = select(Payment).where(
        Payment.order_id == order.id,
        Payment.idempotency_key == idempotency_key,
    )
    existing_payment = (await session.scalars(existing_payment_statement)).one_or_none()

    if existing_payment is not None:
        return CreatePaymentResult(
            payment=existing_payment,
            is_reused_payment=True,
        )

    if (
        order.status is not OrderStatus.PENDING_PAYMENT
        or order.reservation_expires_at <= now
    ):
        raise OrderPaymentUnavailableError("Order is unavailable for payment")

    pending_payment_statement = (
        select(Payment)
        .where(
            Payment.order_id == order.id,
            Payment.status == PaymentStatus.PENDING,
        )
        .with_for_update()
    )
    pending_payment = (await session.scalars(pending_payment_statement)).one_or_none()

    if pending_payment is not None:
        return CreatePaymentResult(
            payment=pending_payment,
            is_reused_payment=True,
        )

    payment = Payment(
        order_id=order.id,
        idempotency_key=idempotency_key,
        provider=provider.code,
        amount=order.total_amount,
        currency=order.currency,
    )
    session.add(payment)
    await session.flush()

    provider_result = await provider.create_payment(
        ProviderPaymentCreateRequest(
            payment_id=payment.id,
            order_id=order.id,
            amount=payment.amount,
            currency=payment.currency,
        ),
    )
    payment.provider_payment_id = provider_result.provider_payment_id
    payment.payment_url = provider_result.payment_url
    await session.flush()

    return CreatePaymentResult(
        payment=payment,
        is_reused_payment=False,
    )


async def mark_payment_succeeded(
    session: AsyncSession,
    provider: str,
    provider_payment_id: str,
    amount: int,
    currency: str,
    now: datetime,
) -> PaymentWebhookResult:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")

    payment_lookup_statement = select(Payment).where(
        Payment.provider == provider,
        Payment.provider_payment_id == provider_payment_id,
    )
    payment_lookup = (await session.scalars(payment_lookup_statement)).one_or_none()

    if payment_lookup is None:
        raise PaymentWebhookNotFoundError("Payment is not found")

    order_statement = (
        select(Order).where(Order.id == payment_lookup.order_id).with_for_update()
    )
    order = (await session.scalars(order_statement)).one_or_none()
    if order is None:
        raise PaymentReservationIntegrityError("Payment order is missing")

    payment_statement = (
        select(Payment).where(Payment.id == payment_lookup.id).with_for_update()
    )
    payment = (await session.scalars(payment_statement)).one_or_none()
    if payment is None:
        raise PaymentReservationIntegrityError("Payment is missing")

    if payment.amount != amount or payment.currency != currency:
        raise PaymentWebhookValidationError("Payment amount or currency is invalid")

    if payment.status is PaymentStatus.SUCCEEDED:
        return PaymentWebhookResult(
            payment=payment,
            order=order,
            is_duplicate=True,
        )

    if payment.status is not PaymentStatus.PENDING:
        raise PaymentWebhookValidationError("Payment status is invalid")

    if (
        order.status is not OrderStatus.PENDING_PAYMENT
        or order.reservation_expires_at <= now
    ):
        raise PaymentWebhookOrderUnavailableError(
            "Order is unavailable for payment confirmation",
        )

    order_items_statement = (
        select(OrderItem)
        .where(OrderItem.order_id == order.id)
        .order_by(OrderItem.product_variant_id)
        .with_for_update()
    )
    order_items = tuple((await session.scalars(order_items_statement)).all())
    variant_ids = sorted({item.product_variant_id for item in order_items})
    variants_statement = (
        select(ProductVariant)
        .where(ProductVariant.id.in_(variant_ids))
        .order_by(ProductVariant.id)
        .with_for_update()
    )
    variants = tuple((await session.scalars(variants_statement)).all())
    variants_by_id = {variant.id: variant for variant in variants}

    for item in order_items:
        variant = variants_by_id.get(item.product_variant_id)
        if variant is None:
            raise PaymentReservationIntegrityError(
                "Order item product variant is missing",
            )

        if (
            variant.stock_quantity < item.quantity
            or variant.reserved_quantity < item.quantity
        ):
            raise PaymentReservationIntegrityError(
                "Product variant reservation is lower than order quantity",
            )

        variant.stock_quantity -= item.quantity
        variant.reserved_quantity -= item.quantity

    payment.status = PaymentStatus.SUCCEEDED
    payment.succeeded_at = now
    order.status = OrderStatus.PAID
    await session.flush()

    return PaymentWebhookResult(
        payment=payment,
        order=order,
        is_duplicate=False,
    )
