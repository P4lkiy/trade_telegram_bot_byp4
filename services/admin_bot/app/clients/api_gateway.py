from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

import httpx

INTERNAL_SECRET_HEADER = "X-Admin-Bot-Internal-Secret"


class ApiGatewayError(Exception):
    pass


class ApiGatewayUnavailableError(ApiGatewayError):
    pass


class ApiGatewayAuthenticationError(ApiGatewayError):
    pass


class ApiGatewayResponseError(ApiGatewayError):
    pass


@dataclass(frozen=True)
class AdminActor:
    telegram_user_id: int
    telegram_username: str | None
    first_name: str
    last_name: str | None
    language_code: str | None


@dataclass(frozen=True)
class IssuedAccessCode:
    id: UUID
    access_code: str
    expires_at: datetime


@dataclass(frozen=True)
class PendingReviewOrderItem:
    product_title: str
    variant_title: str
    quantity: int


@dataclass(frozen=True)
class PendingReviewOrder:
    id: UUID
    payment_method: str
    total_amount: int
    currency: str
    delivery_title: str
    pickup_point_code: str | None
    items: tuple[PendingReviewOrderItem, ...]


@dataclass(frozen=True)
class AdminOrder:
    id: UUID
    status: str
    payment_method: str
    payment_status: str | None


class ApiGatewayClient:
    def __init__(
        self,
        http_client: httpx.AsyncClient,
        internal_api_secret: str,
    ) -> None:
        self._http_client = http_client
        self._internal_api_secret = internal_api_secret

    async def create_access_code(
        self,
        admin: AdminActor,
        expires_in_days: int = 7,
    ) -> IssuedAccessCode:
        if not 1 <= expires_in_days <= 30:
            raise ValueError("expires_in_days must be between 1 and 30")

        try:
            response = await self._http_client.post(
                "/internal/admin/access-codes",
                headers={
                    INTERNAL_SECRET_HEADER: self._internal_api_secret,
                },
                json={
                    "admin": {
                        "telegram_user_id": admin.telegram_user_id,
                        "telegram_username": admin.telegram_username,
                        "first_name": admin.first_name,
                        "last_name": admin.last_name,
                        "language_code": admin.language_code,
                    },
                    "expires_in_days": expires_in_days,
                },
            )
        except httpx.HTTPError as error:
            raise ApiGatewayUnavailableError(
                "API Gateway is unavailable",
            ) from error

        if response.status_code in {401, 403}:
            raise ApiGatewayAuthenticationError(
                "API Gateway rejected internal authentication",
            )

        if response.status_code != 201:
            raise ApiGatewayResponseError(
                "API Gateway returned an unexpected response",
            )

        try:
            payload = response.json()

            if not isinstance(payload, dict):
                raise TypeError("Response must be an object")

            raw_code = payload["access_code"]
            expires_at = payload["expires_at"]

            if not isinstance(raw_code, str) or not raw_code:
                raise TypeError("Response contains an invalid access code")

            if not raw_code:
                raise ValueError("Response contains an empty access code")

            if not isinstance(expires_at, str):
                raise TypeError("Response contains an invalid expiry type")

            parsed_expires_at = datetime.fromisoformat(expires_at)

            if parsed_expires_at.tzinfo is None:
                raise ValueError("Response expiry must be timezone-aware")

            return IssuedAccessCode(
                id=UUID(str(payload["id"])),
                access_code=raw_code,
                expires_at=parsed_expires_at,
            )
        except (KeyError, TypeError, ValueError) as error:
            raise ApiGatewayResponseError(
                "API Gateway returned an invalid response",
            ) from error

    async def get_pending_review_orders(
        self,
        limit: int = 20,
    ) -> tuple[PendingReviewOrder, ...]:
        if not 1 <= limit <= 100:
            raise ValueError("limit must be between 1 and 100")

        try:
            response = await self._http_client.get(
                "/internal/admin/orders/pending-review",
                headers=self._build_internal_headers(),
                params={"limit": limit},
            )
        except httpx.HTTPError as error:
            raise ApiGatewayUnavailableError(
                "API Gateway is unavailable",
            ) from error

        self._ensure_success(response=response, expected_status_codes={200})

        try:
            payload = response.json()
            if not isinstance(payload, dict):
                raise TypeError("Response must be an object")

            raw_orders = payload["items"]
            if not isinstance(raw_orders, list):
                raise TypeError("Orders must be a list")

            return tuple(
                self._parse_pending_review_order(raw_order) for raw_order in raw_orders
            )
        except (KeyError, TypeError, ValueError) as error:
            raise ApiGatewayResponseError(
                "API Gateway returned an invalid response",
            ) from error

    async def accept_order(
        self,
        order_id: UUID,
        admin: AdminActor,
    ) -> AdminOrder:
        return await self._post_order_action(
            path=f"/internal/admin/orders/{order_id}/accept",
            admin=admin,
        )

    async def confirm_cash_payment(
        self,
        order_id: UUID,
        admin: AdminActor,
    ) -> AdminOrder:
        return await self._post_order_action(
            path=f"/internal/admin/orders/{order_id}/cash/confirm-payment",
            admin=admin,
        )

    async def cancel_order(
        self,
        order_id: UUID,
        admin: AdminActor,
        reason: str = "order_rejected",
    ) -> AdminOrder:
        if not reason or len(reason) > 128:
            raise ValueError("reason must contain from 1 to 128 characters")

        return await self._post_order_action(
            path=f"/internal/admin/orders/{order_id}/cancel",
            admin=admin,
            extra_payload={"reason": reason},
        )

    def _build_internal_headers(self) -> dict[str, str]:
        return {INTERNAL_SECRET_HEADER: self._internal_api_secret}

    @staticmethod
    def _build_admin_payload(admin: AdminActor) -> dict[str, object]:
        return {
            "admin": {
                "telegram_user_id": admin.telegram_user_id,
                "telegram_username": admin.telegram_username,
                "first_name": admin.first_name,
                "last_name": admin.last_name,
                "language_code": admin.language_code,
            },
        }

    async def _post_order_action(
        self,
        path: str,
        admin: AdminActor,
        extra_payload: dict[str, object] | None = None,
    ) -> AdminOrder:
        payload = self._build_admin_payload(admin)
        if extra_payload is not None:
            payload.update(extra_payload)

        try:
            response = await self._http_client.post(
                path,
                headers=self._build_internal_headers(),
                json=payload,
            )
        except httpx.HTTPError as error:
            raise ApiGatewayUnavailableError(
                "API Gateway is unavailable",
            ) from error

        self._ensure_success(response=response, expected_status_codes={200})

        try:
            return self._parse_admin_order(response.json())
        except (KeyError, TypeError, ValueError) as error:
            raise ApiGatewayResponseError(
                "API Gateway returned an invalid response",
            ) from error

    @staticmethod
    def _ensure_success(
        response: httpx.Response,
        expected_status_codes: set[int],
    ) -> None:
        if response.status_code in {401, 403}:
            raise ApiGatewayAuthenticationError(
                "API Gateway rejected internal authentication",
            )

        if response.status_code not in expected_status_codes:
            raise ApiGatewayResponseError(
                "API Gateway returned an unexpected response",
            )

    @classmethod
    def _parse_pending_review_order(cls, raw_order: object) -> PendingReviewOrder:
        if not isinstance(raw_order, dict):
            raise TypeError("Order must be an object")

        raw_items = raw_order["items"]
        if not isinstance(raw_items, list):
            raise TypeError("Order items must be a list")

        raw_delivery = raw_order["delivery"]
        if not isinstance(raw_delivery, dict):
            raise TypeError("Order delivery must be an object")

        pickup_point_code = raw_delivery["pickup_point_code"]
        if pickup_point_code is not None and not isinstance(pickup_point_code, str):
            raise TypeError("Pickup point code must be a string or null")

        return PendingReviewOrder(
            id=UUID(cls._require_string(raw_order["id"], "Order ID")),
            payment_method=cls._require_string(
                raw_order["payment_method"],
                "Payment method",
            ),
            total_amount=cls._require_positive_int(
                raw_order["total_amount"],
                "Order total",
            ),
            currency=cls._require_string(raw_order["currency"], "Order currency"),
            delivery_title=cls._require_string(
                raw_delivery["method_title"],
                "Delivery title",
            ),
            pickup_point_code=pickup_point_code,
            items=tuple(
                cls._parse_pending_review_order_item(item) for item in raw_items
            ),
        )

    @classmethod
    def _parse_pending_review_order_item(
        cls,
        raw_item: object,
    ) -> PendingReviewOrderItem:
        if not isinstance(raw_item, dict):
            raise TypeError("Order item must be an object")

        return PendingReviewOrderItem(
            product_title=cls._require_string(
                raw_item["product_title"],
                "Product title",
            ),
            variant_title=cls._require_string(
                raw_item["variant_title"],
                "Variant title",
            ),
            quantity=cls._require_positive_int(raw_item["quantity"], "Quantity"),
        )

    @classmethod
    def _parse_admin_order(cls, payload: object) -> AdminOrder:
        if not isinstance(payload, dict):
            raise TypeError("Response must be an object")

        raw_payment = payload["payment"]
        if raw_payment is not None and not isinstance(raw_payment, dict):
            raise TypeError("Payment must be an object or null")

        return AdminOrder(
            id=UUID(cls._require_string(payload["id"], "Order ID")),
            status=cls._require_string(payload["status"], "Order status"),
            payment_method=cls._require_string(
                payload["payment_method"],
                "Payment method",
            ),
            payment_status=(
                cls._require_string(raw_payment["status"], "Payment status")
                if raw_payment is not None
                else None
            ),
        )

    @staticmethod
    def _require_string(value: object, label: str) -> str:
        if not isinstance(value, str) or not value:
            raise TypeError(f"{label} must be a non-empty string")

        return value

    @staticmethod
    def _require_positive_int(value: object, label: str) -> int:
        if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
            raise TypeError(f"{label} must be a positive integer")

        return value
