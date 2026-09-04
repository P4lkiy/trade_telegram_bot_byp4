from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.order import (
    Order,
    OrderItem,
    OrderPaymentMethod,
    OrderStatus,
)
from app.db.models.inventory import InventoryMovementType
from app.db.models.payment import Payment, PaymentStatus
from app.db.models.product import ProductVariant
from app.db.models.status_event import StatusEventSource
from app.payment_providers.base import ProviderPaymentCreateResult
from app.services.inventory import apply_inventory_movement
from app.services.status_events import record_order_status_event


class OrderPaymentUnavailableError(ValueError):
    pass


class PaymentCreationUnavailableError(ValueError):
    pass


class PaymentCreationStateError(RuntimeError):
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
class PreparePaymentResult:
    payment: Payment
    reservation_expires_at: datetime
    requires_provider_creation: bool
    is_reused_payment: bool


@dataclass(frozen=True)
class CompletePaymentCreationResult:
    payment: Payment
    order_is_available: bool


@dataclass(frozen=True)
class PaymentWebhookResult:
    payment: Payment
    order: Order
    is_duplicate: bool


async def prepare_payment(
    session: AsyncSession,
    user_id: UUID,
    order_id: UUID,
    idempotency_key: UUID,
    provider_code: str,
    now: datetime,
) -> PreparePaymentResult:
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

    if (
        order.payment_method is not OrderPaymentMethod.CRYPTO
        or order.status
        not in {OrderStatus.AWAITING_PAYMENT, OrderStatus.PENDING_PAYMENT}
        or order.reservation_expires_at <= now
    ):
        raise OrderPaymentUnavailableError("Order is unavailable for payment")

    existing_payment_statement = select(Payment).where(
        Payment.order_id == order.id,
        Payment.idempotency_key == idempotency_key,
    )
    existing_payment = (await session.scalars(existing_payment_statement)).one_or_none()

    if existing_payment is not None:
        if existing_payment.status in {
            PaymentStatus.FAILED,
            PaymentStatus.CANCELED,
            PaymentStatus.REFUNDED,
        }:
            raise PaymentCreationUnavailableError(
                "Payment creation failed; use a new idempotency key",
            )

        return PreparePaymentResult(
            payment=existing_payment,
            reservation_expires_at=order.reservation_expires_at,
            requires_provider_creation=(
                existing_payment.status is PaymentStatus.CREATING
            ),
            is_reused_payment=True,
        )

    pending_payment_statement = (
        select(Payment)
        .where(
            Payment.order_id == order.id,
            Payment.status.in_(
                (
                    PaymentStatus.CREATING,
                    PaymentStatus.PENDING,
                ),
            ),
        )
        .with_for_update()
    )
    pending_payment = (await session.scalars(pending_payment_statement)).one_or_none()

    if pending_payment is not None:
        return PreparePaymentResult(
            payment=pending_payment,
            reservation_expires_at=order.reservation_expires_at,
            requires_provider_creation=(
                pending_payment.status is PaymentStatus.CREATING
            ),
            is_reused_payment=True,
        )

    payment = Payment(
        order_id=order.id,
        idempotency_key=idempotency_key,
        provider=provider_code,
        status=PaymentStatus.CREATING,
        amount=order.total_amount,
        currency=order.currency,
    )
    session.add(payment)
    await session.flush()

    return PreparePaymentResult(
        payment=payment,
        reservation_expires_at=order.reservation_expires_at,
        requires_provider_creation=True,
        is_reused_payment=False,
    )


async def complete_payment_creation(
    session: AsyncSession,
    payment_id: UUID,
    provider_result: ProviderPaymentCreateResult,
    now: datetime,
) -> CompletePaymentCreationResult:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")

    if not provider_result.provider_payment_id or not provider_result.payment_url:
        raise ValueError("Provider payment result is incomplete")

    payment_lookup_statement = select(Payment).where(Payment.id == payment_id)
    payment_lookup = (await session.scalars(payment_lookup_statement)).one_or_none()
    if payment_lookup is None:
        raise PaymentCreationStateError("Payment is missing")

    order_statement = (
        select(Order).where(Order.id == payment_lookup.order_id).with_for_update()
    )
    order = (await session.scalars(order_statement)).one_or_none()
    if order is None:
        raise PaymentCreationStateError("Payment order is missing")

    payment_statement = (
        select(Payment).where(Payment.id == payment_lookup.id).with_for_update()
    )
    payment = (await session.scalars(payment_statement)).one_or_none()
    if payment is None:
        raise PaymentCreationStateError("Payment is missing")

    if payment.status is PaymentStatus.PENDING:
        return CompletePaymentCreationResult(
            payment=payment,
            order_is_available=(
                order.status
                in {OrderStatus.AWAITING_PAYMENT, OrderStatus.PENDING_PAYMENT}
                and order.reservation_expires_at > now
            ),
        )

    if payment.status is not PaymentStatus.CREATING:
        raise PaymentCreationStateError("Payment is not being created")

    if (
        order.status not in {OrderStatus.AWAITING_PAYMENT, OrderStatus.PENDING_PAYMENT}
        or order.reservation_expires_at <= now
    ):
        payment.status = PaymentStatus.FAILED
        payment.failure_code = "order_unavailable"
        payment.failed_at = now
        payment.provider_payment_id = provider_result.provider_payment_id
        payment.payment_url = None
        await session.flush()

        return CompletePaymentCreationResult(
            payment=payment,
            order_is_available=False,
        )

    payment.provider_payment_id = provider_result.provider_payment_id
    payment.payment_url = provider_result.payment_url
    payment.status = PaymentStatus.PENDING
    await session.flush()

    return CompletePaymentCreationResult(
        payment=payment,
        order_is_available=True,
    )


async def fail_payment_creation(
    session: AsyncSession,
    payment_id: UUID,
    failure_code: str,
    now: datetime,
) -> Payment:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")

    payment_statement = (
        select(Payment).where(Payment.id == payment_id).with_for_update()
    )
    payment = (await session.scalars(payment_statement)).one_or_none()
    if payment is None:
        raise PaymentCreationStateError("Payment is missing")

    if payment.status is PaymentStatus.CREATING:
        payment.status = PaymentStatus.FAILED
        payment.failure_code = failure_code
        payment.failed_at = now
        await session.flush()

    return payment


async def mark_payment_succeeded(
    session: AsyncSession,
    provider: str,
    provider_payment_id: str,
    amount: int,
    currency: str,
    now: datetime,
    expected_payment_id: UUID | None = None,
    provider_paid_at: datetime | None = None,
) -> PaymentWebhookResult:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    if provider_paid_at is not None and (
        provider_paid_at.tzinfo is None or provider_paid_at.utcoffset() is None
    ):
        raise ValueError("provider_paid_at must be timezone-aware")

    payment_confirmation_at = provider_paid_at or now

    payment_lookup_statement = select(Payment).where(
        Payment.provider == provider,
        Payment.provider_payment_id == provider_payment_id,
    )
    payment_lookup = (await session.scalars(payment_lookup_statement)).one_or_none()

    if payment_lookup is None:
        raise PaymentWebhookNotFoundError("Payment is not found")

    if expected_payment_id is not None and payment_lookup.id != expected_payment_id:
        raise PaymentWebhookValidationError("Payment payload is invalid")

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
        order.status not in {OrderStatus.AWAITING_PAYMENT, OrderStatus.PENDING_PAYMENT}
        or order.reservation_expires_at <= payment_confirmation_at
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

        apply_inventory_movement(
            session=session,
            product_variant=variant,
            movement_type=InventoryMovementType.SOLD,
            stock_quantity_delta=-item.quantity,
            reserved_quantity_delta=-item.quantity,
            order_id=order.id,
            payment_id=payment.id,
            reason="Payment confirmed by provider",
        )

    previous_order_status = order.status
    payment.status = PaymentStatus.SUCCEEDED
    payment.succeeded_at = payment_confirmation_at
    order.status = OrderStatus.PAID
    record_order_status_event(
        session=session,
        order_id=order.id,
        previous_status=previous_order_status,
        new_status=order.status,
        actor_user_id=None,
        source=StatusEventSource.PAYMENT_PROVIDER,
        reason_code="payment_confirmed",
        now=payment_confirmation_at,
    )
    await session.flush()

    return PaymentWebhookResult(
        payment=payment,
        order=order,
        is_duplicate=False,
    )
