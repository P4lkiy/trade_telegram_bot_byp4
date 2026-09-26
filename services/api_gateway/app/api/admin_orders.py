from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.admin_actor import AdminActorRequest
from app.api.dependencies import require_admin_bot_internal_auth
from app.core.config import settings
from app.db.models.delivery import DeliveryMethodKind, DeliveryStatus
from app.db.models.notification import NotificationEventType
from app.db.models.order import OrderPaymentMethod, OrderStatus
from app.db.models.payment import PaymentStatus
from app.db.models.status_event import StatusEventSource
from app.db.models.user import User
from app.db.session import get_db_session
from app.services.cash_orders import (
    AdminOrderDecision,
    AdminOrderNotFoundError,
    AdminOrderReservationIntegrityError,
    AdminOrderUnavailableError,
    PendingReviewOrderDetails,
    accept_order,
    cancel_order,
    confirm_cash_payment,
    get_pending_review_orders,
)
from app.services.admin_order_browser import OrderBucket, browse_admin_orders
from app.services.order_fulfillment import (
    AdminOrderDetails,
    AdminOrderDetailsIntegrityError,
    AdminOrderDetailsNotFoundError,
    DeliveryStatusUpdate,
    DeliveryTransitionUnavailableError,
    get_admin_order_details,
    update_delivery_status,
)
from app.services.order_notifications import (
    OrderNotificationRecipientNotFoundError,
    enqueue_customer_order_notification,
)
from app.services.status_events import OrderStatusHistory, get_order_status_history
from app.security.delivery_pii import (
    DeliveryPiiCiphertextError,
    DeliveryPiiEncryptionKeyError,
    decrypt_delivery_pii,
)
from app.services.users import upsert_telegram_user

router = APIRouter(
    prefix="/internal/admin/orders",
    tags=["internal-admin-orders"],
    dependencies=[Depends(require_admin_bot_internal_auth)],
)


class AcceptOrderRequest(BaseModel):
    admin: AdminActorRequest


class ConfirmCashPaymentRequest(BaseModel):
    admin: AdminActorRequest


class CancelOrderRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    admin: AdminActorRequest
    reason: str = Field(
        default="order_rejected",
        min_length=1,
        max_length=128,
    )


class UpdateDeliveryStatusRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    admin: AdminActorRequest
    status: DeliveryStatus
    tracking_number: str | None = Field(default=None, min_length=1, max_length=128)


class AdminOrderItemResponse(BaseModel):
    product_variant_id: UUID
    product_title: str
    variant_title: str
    sku: str
    quantity: int
    unit_price_amount: int
    line_total_amount: int
    currency: str


class AdminOrderDeliveryResponse(BaseModel):
    method_code: str
    method_kind: DeliveryMethodKind
    method_title: str
    price_amount: int
    currency: str
    pickup_point_code: str | None


class AdminOrderDetailsDeliveryResponse(AdminOrderDeliveryResponse):
    status: DeliveryStatus
    tracking_number: str | None
    shipped_at: datetime | None
    delivered_at: datetime | None
    recipient_name: str | None
    recipient_phone: str | None
    address: str | None


class PendingReviewOrderResponse(BaseModel):
    id: UUID
    payment_method: OrderPaymentMethod
    status: OrderStatus
    currency: str
    total_amount: int
    reservation_expires_at: datetime
    created_at: datetime
    items: list[AdminOrderItemResponse]
    delivery: AdminOrderDeliveryResponse


class AdminOrderPaymentResponse(BaseModel):
    id: UUID
    status: PaymentStatus
    provider: str
    amount: int
    currency: str
    confirmed_by_user_id: UUID | None
    succeeded_at: datetime | None


class AdminOrderResponse(BaseModel):
    id: UUID
    status: OrderStatus
    payment_method: OrderPaymentMethod
    currency: str
    total_amount: int
    reservation_expires_at: datetime
    created_at: datetime
    accepted_by_user_id: UUID | None
    accepted_at: datetime | None
    canceled_by_user_id: UUID | None
    canceled_at: datetime | None
    cancellation_reason: str | None
    payment: AdminOrderPaymentResponse | None


class AdminOrderDetailsResponse(AdminOrderResponse):
    user_id: UUID
    items: list[AdminOrderItemResponse]
    delivery: AdminOrderDetailsDeliveryResponse


class DeliveryStatusUpdateResponse(BaseModel):
    order_id: UUID
    order_status: OrderStatus
    delivery_status: DeliveryStatus
    tracking_number: str | None
    shipped_at: datetime | None
    delivered_at: datetime | None
    updated_by_user_id: UUID | None


class OrderStatusEventResponse(BaseModel):
    previous_status: OrderStatus | None
    new_status: OrderStatus
    actor_user_id: UUID | None
    source: StatusEventSource
    reason_code: str | None
    created_at: datetime


class DeliveryStatusEventResponse(BaseModel):
    previous_status: DeliveryStatus | None
    new_status: DeliveryStatus
    actor_user_id: UUID | None
    source: StatusEventSource
    reason_code: str | None
    tracking_number: str | None
    created_at: datetime


class AdminOrderStatusHistoryResponse(BaseModel):
    order_id: UUID
    order_events: list[OrderStatusEventResponse]
    delivery_events: list[DeliveryStatusEventResponse]


class PendingReviewOrderListResponse(BaseModel):
    items: list[PendingReviewOrderResponse]


class AdminOrderSummaryResponse(BaseModel):
    id: UUID
    status: OrderStatus
    delivery_status: DeliveryStatus
    payment_method: OrderPaymentMethod
    total_amount: int
    currency: str
    created_at: datetime


class AdminOrderBrowseResponse(BaseModel):
    items: list[AdminOrderSummaryResponse]
    has_more: bool


def build_admin_order_response(decision: AdminOrderDecision) -> AdminOrderResponse:
    order = decision.order
    payment = decision.payment

    return AdminOrderResponse(
        id=order.id,
        status=order.status,
        payment_method=order.payment_method,
        currency=order.currency,
        total_amount=order.total_amount,
        reservation_expires_at=order.reservation_expires_at,
        created_at=order.created_at,
        accepted_by_user_id=order.accepted_by_user_id,
        accepted_at=order.accepted_at,
        canceled_by_user_id=order.canceled_by_user_id,
        canceled_at=order.canceled_at,
        cancellation_reason=order.cancellation_reason,
        payment=(
            AdminOrderPaymentResponse(
                id=payment.id,
                status=payment.status,
                provider=payment.provider,
                amount=payment.amount,
                currency=payment.currency,
                confirmed_by_user_id=payment.confirmed_by_user_id,
                succeeded_at=payment.succeeded_at,
            )
            if payment is not None
            else None
        ),
    )


def build_pending_review_order_response(
    details: PendingReviewOrderDetails,
) -> PendingReviewOrderResponse:
    return PendingReviewOrderResponse(
        id=details.order.id,
        payment_method=details.order.payment_method,
        status=details.order.status,
        currency=details.order.currency,
        total_amount=details.order.total_amount,
        reservation_expires_at=details.order.reservation_expires_at,
        created_at=details.order.created_at,
        items=[
            AdminOrderItemResponse(
                product_variant_id=item.product_variant_id,
                product_title=item.product_title,
                variant_title=item.variant_title,
                sku=item.sku,
                quantity=item.quantity,
                unit_price_amount=item.unit_price_amount,
                line_total_amount=item.line_total_amount,
                currency=item.currency,
            )
            for item in details.items
        ],
        delivery=AdminOrderDeliveryResponse(
            method_code=details.delivery.method_code,
            method_kind=details.delivery.method_kind,
            method_title=details.delivery.method_title,
            price_amount=details.delivery.price_amount,
            currency=details.delivery.currency,
            pickup_point_code=details.delivery.pickup_point_code,
        ),
    )


def build_admin_order_details_response(
    details: AdminOrderDetails,
    include_recipient_details: bool,
) -> AdminOrderDetailsResponse:
    summary = build_admin_order_response(
        AdminOrderDecision(
            order=details.order,
            payment=details.payment,
            is_idempotent_replay=False,
        ),
    )
    delivery = details.delivery
    recipient_name: str | None = None
    recipient_phone: str | None = None
    address: str | None = None

    if include_recipient_details:
        recipient_name = decrypt_delivery_value(delivery.recipient_name_encrypted)
        recipient_phone = decrypt_delivery_value(delivery.recipient_phone_encrypted)
        address = decrypt_delivery_value(delivery.address_encrypted)

    return AdminOrderDetailsResponse(
        **summary.model_dump(),
        user_id=details.order.user_id,
        items=[
            AdminOrderItemResponse(
                product_variant_id=item.product_variant_id,
                product_title=item.product_title,
                variant_title=item.variant_title,
                sku=item.sku,
                quantity=item.quantity,
                unit_price_amount=item.unit_price_amount,
                line_total_amount=item.line_total_amount,
                currency=item.currency,
            )
            for item in details.items
        ],
        delivery=AdminOrderDetailsDeliveryResponse(
            method_code=delivery.method_code,
            method_kind=delivery.method_kind,
            method_title=delivery.method_title,
            status=delivery.status,
            price_amount=delivery.price_amount,
            currency=delivery.currency,
            pickup_point_code=delivery.pickup_point_code,
            tracking_number=delivery.tracking_number,
            shipped_at=delivery.shipped_at,
            delivered_at=delivery.delivered_at,
            recipient_name=recipient_name,
            recipient_phone=recipient_phone,
            address=address,
        ),
    )


def build_delivery_status_update_response(
    update: DeliveryStatusUpdate,
) -> DeliveryStatusUpdateResponse:
    return DeliveryStatusUpdateResponse(
        order_id=update.order.id,
        order_status=update.order.status,
        delivery_status=update.delivery.status,
        tracking_number=update.delivery.tracking_number,
        shipped_at=update.delivery.shipped_at,
        delivered_at=update.delivery.delivered_at,
        updated_by_user_id=update.delivery.updated_by_user_id,
    )


def build_admin_order_status_history_response(
    order_id: UUID,
    history: OrderStatusHistory,
) -> AdminOrderStatusHistoryResponse:
    return AdminOrderStatusHistoryResponse(
        order_id=order_id,
        order_events=[
            OrderStatusEventResponse(
                previous_status=event.previous_status,
                new_status=event.new_status,
                actor_user_id=event.actor_user_id,
                source=event.source,
                reason_code=event.reason_code,
                created_at=event.created_at,
            )
            for event in history.order_events
        ],
        delivery_events=[
            DeliveryStatusEventResponse(
                previous_status=event.previous_status,
                new_status=event.new_status,
                actor_user_id=event.actor_user_id,
                source=event.source,
                reason_code=event.reason_code,
                tracking_number=event.tracking_number,
                created_at=event.created_at,
            )
            for event in history.delivery_events
        ],
    )


def decrypt_delivery_value(encrypted_value: str | None) -> str | None:
    if encrypted_value is None:
        return None

    encryption_key = settings.delivery_pii_encryption_key
    if encryption_key is None:
        raise DeliveryPiiEncryptionKeyError("Delivery PII encryption is not configured")

    return decrypt_delivery_pii(
        encrypted_value=encrypted_value,
        encryption_key=encryption_key.get_secret_value(),
    )


@router.get("/pending-review", response_model=PendingReviewOrderListResponse)
async def list_pending_review_orders(
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> PendingReviewOrderListResponse:
    try:
        details = await get_pending_review_orders(
            session=db_session,
            limit=limit,
        )
    except (
        AdminOrderReservationIntegrityError,
        OrderNotificationRecipientNotFoundError,
        SQLAlchemyError,
    ) as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    return PendingReviewOrderListResponse(
        items=[build_pending_review_order_response(item) for item in details],
    )


@router.get("/browse", response_model=AdminOrderBrowseResponse)
async def browse_orders_for_admin(
    response: Response,
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
    bucket: OrderBucket | None = None,
    query: Annotated[
        str | None, Query(pattern=r"^(?:[0-9a-fA-F]{8}|[0-9a-fA-F-]{36})$")
    ] = None,
    offset: Annotated[int, Query(ge=0, le=10000)] = 0,
    limit: Annotated[int, Query(ge=1, le=20)] = 10,
) -> AdminOrderBrowseResponse:
    response.headers["Cache-Control"] = "no-store"
    if bucket is None and query is None:
        raise HTTPException(status_code=422, detail="Bucket or query is required")
    if query is not None and len(query) == 36:
        try:
            UUID(query)
        except ValueError as error:
            raise HTTPException(status_code=422, detail="Invalid order ID") from error

    try:
        page = await browse_admin_orders(
            session=db_session, bucket=bucket, query=query, offset=offset, limit=limit
        )
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    return AdminOrderBrowseResponse(
        items=[
            AdminOrderSummaryResponse.model_validate(item.__dict__)
            for item in page.items
        ],
        has_more=page.has_more,
    )


@router.get("/{order_id}", response_model=AdminOrderDetailsResponse)
async def get_admin_order(
    order_id: UUID,
    response: Response,
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
    include_recipient_details: bool = False,
) -> AdminOrderDetailsResponse:
    response.headers["Cache-Control"] = "no-store"

    try:
        details = await get_admin_order_details(
            session=db_session,
            order_id=order_id,
        )
        return build_admin_order_details_response(
            details=details,
            include_recipient_details=include_recipient_details,
        )
    except AdminOrderDetailsNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Order not found",
        ) from error
    except (
        AdminOrderDetailsIntegrityError,
        DeliveryPiiCiphertextError,
        DeliveryPiiEncryptionKeyError,
        SQLAlchemyError,
    ) as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error


@router.get(
    "/{order_id}/status-history",
    response_model=AdminOrderStatusHistoryResponse,
)
async def get_admin_order_status_history(
    order_id: UUID,
    response: Response,
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> AdminOrderStatusHistoryResponse:
    response.headers["Cache-Control"] = "no-store"

    try:
        history = await get_order_status_history(
            session=db_session,
            order_id=order_id,
        )
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    if history is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Order not found",
        )

    return build_admin_order_status_history_response(
        order_id=order_id,
        history=history,
    )


@router.post("/{order_id}/accept", response_model=AdminOrderResponse)
async def accept_order_for_admin(
    order_id: UUID,
    payload: AcceptOrderRequest,
    response: Response,
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> AdminOrderResponse:
    try:
        admin = await upsert_admin_user(session=db_session, payload=payload.admin)
        decision = await accept_order(
            session=db_session,
            order_id=order_id,
            accepted_by_user_id=admin.id,
            crypto_payment_reservation_ttl_seconds=(
                settings.order_reservation_ttl_seconds
            ),
            cash_payment_reservation_ttl_seconds=(
                settings.cash_order_reservation_ttl_seconds
            ),
            now=datetime.now(UTC),
        )
        if not decision.is_idempotent_replay:
            await enqueue_customer_order_notification(
                session=db_session,
                order=decision.order,
                event_type=NotificationEventType.ORDER_ACCEPTED,
            )
        await db_session.commit()
    except AdminOrderNotFoundError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Order not found",
        ) from error
    except AdminOrderUnavailableError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Order is unavailable",
        ) from error
    except (
        AdminOrderReservationIntegrityError,
        OrderNotificationRecipientNotFoundError,
        SQLAlchemyError,
    ) as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    if decision.is_idempotent_replay:
        response.status_code = status.HTTP_200_OK

    return build_admin_order_response(decision)


@router.post("/{order_id}/cash/confirm-payment", response_model=AdminOrderResponse)
async def confirm_cash_payment_for_admin(
    order_id: UUID,
    payload: ConfirmCashPaymentRequest,
    response: Response,
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> AdminOrderResponse:
    try:
        admin = await upsert_admin_user(session=db_session, payload=payload.admin)
        decision = await confirm_cash_payment(
            session=db_session,
            order_id=order_id,
            confirmed_by_user_id=admin.id,
            now=datetime.now(UTC),
        )
        if not decision.is_idempotent_replay:
            await enqueue_customer_order_notification(
                session=db_session,
                order=decision.order,
                event_type=NotificationEventType.ORDER_PAID,
            )
        await db_session.commit()
    except AdminOrderNotFoundError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Order not found",
        ) from error
    except AdminOrderUnavailableError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cash payment is unavailable",
        ) from error
    except (
        AdminOrderReservationIntegrityError,
        OrderNotificationRecipientNotFoundError,
        SQLAlchemyError,
    ) as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    if decision.is_idempotent_replay:
        response.status_code = status.HTTP_200_OK

    return build_admin_order_response(decision)


@router.post("/{order_id}/cancel", response_model=AdminOrderResponse)
async def cancel_order_for_admin(
    order_id: UUID,
    payload: CancelOrderRequest,
    response: Response,
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> AdminOrderResponse:
    try:
        admin = await upsert_admin_user(session=db_session, payload=payload.admin)
        decision = await cancel_order(
            session=db_session,
            order_id=order_id,
            canceled_by_user_id=admin.id,
            cancellation_reason=payload.reason,
            now=datetime.now(UTC),
        )
        if not decision.is_idempotent_replay:
            await enqueue_customer_order_notification(
                session=db_session,
                order=decision.order,
                event_type=NotificationEventType.ORDER_CANCELED,
            )
        await db_session.commit()
    except AdminOrderNotFoundError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Order not found",
        ) from error
    except AdminOrderUnavailableError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Order is unavailable",
        ) from error
    except (AdminOrderReservationIntegrityError, SQLAlchemyError) as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    if decision.is_idempotent_replay:
        response.status_code = status.HTTP_200_OK

    return build_admin_order_response(decision)


@router.patch("/{order_id}/delivery", response_model=DeliveryStatusUpdateResponse)
async def update_order_delivery_status(
    order_id: UUID,
    payload: UpdateDeliveryStatusRequest,
    response: Response,
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> DeliveryStatusUpdateResponse:
    try:
        admin = await upsert_admin_user(session=db_session, payload=payload.admin)
        update = await update_delivery_status(
            session=db_session,
            order_id=order_id,
            delivery_status=payload.status,
            tracking_number=payload.tracking_number,
            updated_by_user_id=admin.id,
            now=datetime.now(UTC),
        )
        delivery_event_type = get_delivery_notification_event_type(update)
        if delivery_event_type is not None:
            await enqueue_customer_order_notification(
                session=db_session,
                order=update.order,
                event_type=delivery_event_type,
            )
        await db_session.commit()
    except AdminOrderDetailsNotFoundError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Order not found",
        ) from error
    except DeliveryTransitionUnavailableError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Delivery transition is unavailable",
        ) from error
    except (
        AdminOrderDetailsIntegrityError,
        OrderNotificationRecipientNotFoundError,
        SQLAlchemyError,
    ) as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    if update.is_idempotent_replay:
        response.status_code = status.HTTP_200_OK

    return build_delivery_status_update_response(update)


async def upsert_admin_user(
    session: AsyncSession,
    payload: AdminActorRequest,
) -> User:
    return await upsert_telegram_user(
        session=session,
        telegram_user_id=payload.telegram_user_id,
        telegram_username=payload.telegram_username,
        first_name=payload.first_name,
        last_name=payload.last_name,
        language_code=payload.language_code,
    )


def get_delivery_notification_event_type(
    update: DeliveryStatusUpdate,
) -> NotificationEventType | None:
    if not update.status_changed:
        return None

    return {
        DeliveryStatus.READY: NotificationEventType.DELIVERY_READY,
        DeliveryStatus.SHIPPED: NotificationEventType.DELIVERY_SHIPPED,
        DeliveryStatus.DELIVERED: NotificationEventType.DELIVERY_DELIVERED,
    }.get(update.delivery.status)
