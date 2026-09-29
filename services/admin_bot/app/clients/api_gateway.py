from dataclasses import dataclass
from datetime import datetime
from uuid import UUID, uuid4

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


class ApiGatewayConflictError(ApiGatewayResponseError):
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
class AccessCodeRecord:
    id: UUID
    status: str
    created_at: datetime
    expires_at: datetime
    redeemed_at: datetime | None
    revoked_at: datetime | None
    redeemed_by_telegram_user_id: int | None


@dataclass(frozen=True)
class AccessCodePage:
    items: tuple[AccessCodeRecord, ...]
    has_more: bool


@dataclass(frozen=True)
class AdminProfile:
    telegram_user_id: int
    telegram_username: str | None
    first_name: str | None
    last_name: str | None
    admin_order_notifications_enabled: bool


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
    created_at: datetime
    delivery_title: str
    pickup_point_code: str | None
    items: tuple[PendingReviewOrderItem, ...]


@dataclass(frozen=True)
class AdminOrderSummary:
    id: UUID
    status: str
    delivery_status: str
    payment_method: str
    total_amount: int
    currency: str
    created_at: datetime


@dataclass(frozen=True)
class AdminOrderBrowsePage:
    items: tuple[AdminOrderSummary, ...]
    has_more: bool


@dataclass(frozen=True)
class AdminOrder:
    id: UUID
    status: str
    payment_method: str
    payment_status: str | None


@dataclass(frozen=True)
class AdminOrderDetails:
    id: UUID
    status: str
    payment_method: str
    payment_status: str | None
    total_amount: int
    currency: str
    created_at: datetime
    delivery_title: str
    delivery_kind: str
    delivery_status: str
    tracking_number: str | None
    recipient_name: str | None
    recipient_phone: str | None
    address: str | None
    items: tuple[PendingReviewOrderItem, ...]


@dataclass(frozen=True)
class AdminDeliveryStatusUpdate:
    order_id: UUID
    order_status: str
    delivery_status: str


@dataclass(frozen=True)
class AdminProductSummary:
    id: UUID
    title: str
    is_active: bool


@dataclass(frozen=True)
class AdminProductImage:
    id: UUID
    image_url: str
    sort_order: int


@dataclass(frozen=True)
class AdminProductVariantSummary:
    id: UUID
    product_id: UUID
    title: str
    sku: str
    price_amount: int
    cost_amount: int
    currency: str
    stock_quantity: int
    reserved_quantity: int
    available_quantity: int
    is_active: bool
    images: tuple[AdminProductImage, ...]


@dataclass(frozen=True)
class AdminProductDetails:
    id: UUID
    slug: str
    title: str
    description: str | None
    sort_order: int
    is_active: bool
    images: tuple[AdminProductImage, ...]
    variants: tuple[AdminProductVariantSummary, ...]


@dataclass(frozen=True)
class CreatedProductVariant:
    id: UUID
    product_id: UUID
    sku: str
    title: str
    price_amount: int
    cost_amount: int
    currency: str
    stock_quantity: int
    image_urls: tuple[str, ...]


@dataclass(frozen=True)
class CreatedProduct:
    id: UUID
    slug: str
    title: str
    image_urls: tuple[str, ...]


@dataclass(frozen=True)
class AdminDeliveryMethod:
    id: UUID
    code: str
    kind: str
    title: str
    description: str | None
    price_amount: int
    currency: str
    is_active: bool


@dataclass(frozen=True)
class AnalyticsMoneySummary:
    currency: str
    paid_amount: int
    items_revenue_amount: int
    items_cost_amount: int
    items_profit_amount: int
    paid_orders_count: int


@dataclass(frozen=True)
class AnalyticsTopVariant:
    sku: str
    product_title: str
    variant_title: str
    quantity: int
    revenue_amount: int
    cost_amount: int
    currency: str


@dataclass(frozen=True)
class AnalyticsLowStockVariant:
    sku: str
    product_title: str
    variant_title: str
    stock_quantity: int
    reserved_quantity: int
    available_quantity: int


@dataclass(frozen=True)
class AnalyticsOverview:
    period_start: datetime
    period_end: datetime
    orders_created_count: int
    orders_canceled_count: int
    pending_review_count: int
    awaiting_payment_count: int
    money: tuple[AnalyticsMoneySummary, ...]
    top_variants: tuple[AnalyticsTopVariant, ...]
    low_stock_variants: tuple[AnalyticsLowStockVariant, ...]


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
        request_id: UUID | None = None,
    ) -> IssuedAccessCode:
        if not 1 <= expires_in_days <= 30:
            raise ValueError("expires_in_days must be between 1 and 30")

        request_id = request_id or uuid4()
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
                    "request_id": str(request_id),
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

    async def list_access_codes(
        self, *, offset: int = 0, limit: int = 10
    ) -> AccessCodePage:
        if offset < 0 or not 1 <= limit <= 20:
            raise ValueError("Invalid pagination")
        try:
            response = await self._http_client.get(
                "/internal/admin/access-codes",
                headers=self._build_internal_headers(),
                params={"offset": offset, "limit": limit},
            )
        except httpx.HTTPError as error:
            raise ApiGatewayUnavailableError("API Gateway is unavailable") from error
        self._ensure_success(response=response, expected_status_codes={200})
        try:
            payload = response.json()
            if not isinstance(payload, dict) or not isinstance(payload["items"], list):
                raise TypeError("Invalid code history")
            if not isinstance(payload["has_more"], bool):
                raise TypeError("Invalid pagination marker")
            return AccessCodePage(
                items=tuple(
                    self._parse_access_code_record(item) for item in payload["items"]
                ),
                has_more=payload["has_more"],
            )
        except (KeyError, TypeError, ValueError) as error:
            raise ApiGatewayResponseError(
                "API Gateway returned an invalid response"
            ) from error

    async def find_access_code(self, query: str) -> AccessCodeRecord | None:
        if not query or len(query) > 64:
            raise ValueError("Invalid code query")
        try:
            response = await self._http_client.post(
                "/internal/admin/access-codes/lookup",
                headers=self._build_internal_headers(),
                json={"query": query},
            )
        except httpx.HTTPError as error:
            raise ApiGatewayUnavailableError("API Gateway is unavailable") from error
        if response.status_code == 404:
            return None
        self._ensure_success(response=response, expected_status_codes={200})
        try:
            return self._parse_access_code_record(response.json())
        except (KeyError, TypeError, ValueError) as error:
            raise ApiGatewayResponseError(
                "API Gateway returned an invalid response"
            ) from error

    async def get_admin_profile(self, admin: AdminActor) -> AdminProfile:
        return await self._request_admin_profile(
            "POST", "/internal/admin/profile", self._build_admin_payload(admin)
        )

    async def revoke_access_code(
        self, code_id: UUID, admin: AdminActor
    ) -> AccessCodeRecord:
        try:
            response = await self._http_client.post(
                f"/internal/admin/access-codes/{code_id}/revoke",
                headers=self._build_internal_headers(),
                json=self._build_admin_payload(admin),
            )
        except httpx.HTTPError as error:
            raise ApiGatewayUnavailableError("API Gateway is unavailable") from error
        if response.status_code == 409:
            raise ApiGatewayConflictError("Code already redeemed")
        self._ensure_success(response=response, expected_status_codes={200})
        try:
            record = self._parse_access_code_record(response.json())
            if record.id != code_id or record.status != "revoked":
                raise ValueError("Revoked code response does not match")
            return record
        except (KeyError, TypeError, ValueError) as error:
            raise ApiGatewayResponseError("Invalid revoked code response") from error

    async def set_admin_notifications(
        self, admin: AdminActor, *, enabled: bool
    ) -> AdminProfile:
        payload = self._build_admin_payload(admin)
        payload["enabled"] = enabled
        return await self._request_admin_profile(
            "PATCH", "/internal/admin/profile/notifications", payload
        )

    async def _request_admin_profile(
        self, method: str, path: str, payload: dict[str, object]
    ) -> AdminProfile:
        try:
            response = await self._http_client.request(
                method, path, headers=self._build_internal_headers(), json=payload
            )
        except httpx.HTTPError as error:
            raise ApiGatewayUnavailableError("API Gateway is unavailable") from error
        self._ensure_success(response=response, expected_status_codes={200})
        try:
            raw = response.json()
            if not isinstance(raw, dict):
                raise TypeError("Invalid admin profile")
            telegram_user_id = self._require_positive_int(
                raw["telegram_user_id"], "Telegram user ID"
            )
            enabled = raw["admin_order_notifications_enabled"]
            if not isinstance(enabled, bool):
                raise TypeError("Notification setting must be boolean")
            return AdminProfile(
                telegram_user_id=telegram_user_id,
                telegram_username=self._optional_string(
                    raw["telegram_username"], "Username"
                ),
                first_name=self._optional_string(raw["first_name"], "First name"),
                last_name=self._optional_string(raw["last_name"], "Last name"),
                admin_order_notifications_enabled=enabled,
            )
        except (KeyError, TypeError, ValueError) as error:
            raise ApiGatewayResponseError(
                "API Gateway returned an invalid response"
            ) from error

    @classmethod
    def _parse_access_code_record(cls, payload: object) -> AccessCodeRecord:
        if not isinstance(payload, dict):
            raise TypeError("Access code record must be an object")
        redeemed_by = payload["redeemed_by_telegram_user_id"]
        if redeemed_by is not None:
            redeemed_by = cls._require_positive_int(redeemed_by, "Redeemer ID")
        return AccessCodeRecord(
            id=UUID(cls._require_string(payload["id"], "Code ID")),
            status=cls._require_string(payload["status"], "Code status"),
            created_at=cls._require_datetime(payload["created_at"], "Creation time"),
            expires_at=cls._require_datetime(payload["expires_at"], "Expiry"),
            redeemed_at=(
                cls._require_datetime(payload["redeemed_at"], "Redemption time")
                if payload["redeemed_at"] is not None
                else None
            ),
            revoked_at=(
                cls._require_datetime(payload["revoked_at"], "Revocation time")
                if payload["revoked_at"] is not None
                else None
            ),
            redeemed_by_telegram_user_id=redeemed_by,
        )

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

    async def get_analytics_overview(
        self,
        *,
        period_start: datetime,
        period_end: datetime,
    ) -> AnalyticsOverview:
        if period_start.tzinfo is None or period_start.utcoffset() is None:
            raise ValueError("period_start must be timezone-aware")
        if period_end.tzinfo is None or period_end.utcoffset() is None:
            raise ValueError("period_end must be timezone-aware")
        if period_start >= period_end:
            raise ValueError("period_start must be before period_end")

        try:
            response = await self._http_client.get(
                "/internal/admin/analytics/overview",
                headers=self._build_internal_headers(),
                params={
                    "period_start": period_start.isoformat(),
                    "period_end": period_end.isoformat(),
                },
            )
        except httpx.HTTPError as error:
            raise ApiGatewayUnavailableError("API Gateway is unavailable") from error

        self._ensure_success(response=response, expected_status_codes={200})
        try:
            return self._parse_analytics_overview(response.json())
        except (KeyError, TypeError, ValueError) as error:
            raise ApiGatewayResponseError(
                "API Gateway returned an invalid response",
            ) from error

    async def download_monthly_audit(self, *, year: int, month: int) -> bytes:
        if not 2000 <= year <= 2100 or not 1 <= month <= 12:
            raise ValueError("Invalid audit month")
        try:
            response = await self._http_client.get(
                "/internal/admin/analytics/monthly-audit.csv",
                headers=self._build_internal_headers(),
                params={"year": year, "month": month},
                timeout=30,
            )
        except httpx.HTTPError as error:
            raise ApiGatewayUnavailableError("API Gateway is unavailable") from error
        self._ensure_success(response=response, expected_status_codes={200})
        if not response.headers.get("content-type", "").startswith("text/csv"):
            raise ApiGatewayResponseError("Invalid audit report content type")
        if not response.content or len(response.content) > 10_000_000:
            raise ApiGatewayResponseError("Invalid audit report size")
        return response.content

    async def list_products(
        self,
        limit: int = 50,
        *,
        offset: int = 0,
        recent_first: bool = False,
        is_active: bool | None = None,
        search: str | None = None,
    ) -> tuple[AdminProductSummary, ...]:
        if not 1 <= limit <= 100 or offset < 0:
            raise ValueError("Invalid product pagination")

        params: dict[str, int | str | bool] = {
            "limit": limit,
            "offset": offset,
            "recent_first": str(recent_first).lower(),
        }
        if is_active is not None:
            params["is_active"] = is_active
        if search is not None:
            params["search"] = search

        try:
            response = await self._http_client.get(
                "/internal/admin/products",
                headers=self._build_internal_headers(),
                params=params,
            )
        except httpx.HTTPError as error:
            raise ApiGatewayUnavailableError("API Gateway is unavailable") from error

        self._ensure_success(response=response, expected_status_codes={200})
        try:
            payload = response.json()
            if not isinstance(payload, dict):
                raise TypeError("Response must be an object")

            raw_products = payload["items"]
            if not isinstance(raw_products, list):
                raise TypeError("Products must be a list")

            return tuple(
                self._parse_admin_product_summary(item) for item in raw_products
            )
        except (KeyError, TypeError, ValueError) as error:
            raise ApiGatewayResponseError(
                "API Gateway returned an invalid response",
            ) from error

    async def get_product(self, product_id: UUID) -> AdminProductDetails:
        try:
            response = await self._http_client.get(
                f"/internal/admin/products/{product_id}",
                headers=self._build_internal_headers(),
            )
        except httpx.HTTPError as error:
            raise ApiGatewayUnavailableError("API Gateway is unavailable") from error

        self._ensure_success(response=response, expected_status_codes={200})
        try:
            return self._parse_admin_product_details(response.json())
        except (KeyError, TypeError, ValueError) as error:
            raise ApiGatewayResponseError(
                "API Gateway returned an invalid response",
            ) from error

    async def get_product_by_slug(self, slug: str) -> AdminProductDetails | None:
        try:
            response = await self._http_client.get(
                f"/internal/admin/products/by-slug/{slug}",
                headers=self._build_internal_headers(),
            )
        except httpx.HTTPError as error:
            raise ApiGatewayUnavailableError("API Gateway is unavailable") from error
        if response.status_code == 404:
            return None
        self._ensure_success(response=response, expected_status_codes={200})
        try:
            return self._parse_admin_product_details(response.json())
        except (KeyError, TypeError, ValueError) as error:
            raise ApiGatewayResponseError(
                "API Gateway returned an invalid response",
            ) from error

    async def update_product(
        self,
        product_id: UUID,
        *,
        title: str | None = None,
        description: str | None = None,
        description_is_set: bool = False,
        is_active: bool | None = None,
    ) -> AdminProductDetails:
        payload: dict[str, object] = {}
        if title is not None:
            payload["title"] = title
        if description_is_set:
            payload["description"] = description
        if is_active is not None:
            payload["is_active"] = is_active
        if not payload:
            raise ValueError("At least one product field must be updated")

        try:
            response = await self._http_client.patch(
                f"/internal/admin/products/{product_id}",
                headers=self._build_internal_headers(),
                json=payload,
            )
        except httpx.HTTPError as error:
            raise ApiGatewayUnavailableError("API Gateway is unavailable") from error

        self._ensure_success(response=response, expected_status_codes={200})
        try:
            return self._parse_admin_product_details(response.json())
        except (KeyError, TypeError, ValueError) as error:
            raise ApiGatewayResponseError(
                "API Gateway returned an invalid response",
            ) from error

    async def archive_product(self, product_id: UUID) -> None:
        try:
            response = await self._http_client.delete(
                f"/internal/admin/products/{product_id}",
                headers=self._build_internal_headers(),
            )
        except httpx.HTTPError as error:
            raise ApiGatewayUnavailableError("API Gateway is unavailable") from error

        self._ensure_success(response=response, expected_status_codes={204})

    async def get_product_variant(
        self,
        product_variant_id: UUID,
    ) -> AdminProductVariantSummary:
        try:
            response = await self._http_client.get(
                f"/internal/admin/products/variants/{product_variant_id}",
                headers=self._build_internal_headers(),
            )
        except httpx.HTTPError as error:
            raise ApiGatewayUnavailableError("API Gateway is unavailable") from error

        self._ensure_success(response=response, expected_status_codes={200})
        try:
            return self._parse_admin_product_variant(response.json())
        except (KeyError, TypeError, ValueError) as error:
            raise ApiGatewayResponseError(
                "API Gateway returned an invalid response",
            ) from error

    async def get_product_variant_by_sku(
        self, sku: str
    ) -> AdminProductVariantSummary | None:
        try:
            response = await self._http_client.get(
                f"/internal/admin/products/variants/by-sku/{sku}",
                headers=self._build_internal_headers(),
            )
        except httpx.HTTPError as error:
            raise ApiGatewayUnavailableError("API Gateway is unavailable") from error
        if response.status_code == 404:
            return None
        self._ensure_success(response=response, expected_status_codes={200})
        try:
            return self._parse_admin_product_variant(response.json())
        except (KeyError, TypeError, ValueError) as error:
            raise ApiGatewayResponseError(
                "API Gateway returned an invalid response"
            ) from error

    async def update_product_variant(
        self,
        product_variant_id: UUID,
        *,
        admin: AdminActor,
        title: str | None = None,
        sku: str | None = None,
        price_amount: int | None = None,
        cost_amount: int | None = None,
        stock_quantity: int | None = None,
        stock_adjustment_reason: str | None = None,
        is_active: bool | None = None,
    ) -> None:
        payload = self._build_admin_payload(admin)
        fields = {
            "title": title,
            "sku": sku,
            "price_amount": price_amount,
            "cost_amount": cost_amount,
            "stock_quantity": stock_quantity,
            "stock_adjustment_reason": stock_adjustment_reason,
            "is_active": is_active,
        }
        payload.update(
            {key: value for key, value in fields.items() if value is not None}
        )
        if len(payload) == 1:
            raise ValueError("At least one product variant field must be updated")
        if stock_quantity is not None and stock_adjustment_reason is None:
            raise ValueError("A stock adjustment reason is required")

        try:
            response = await self._http_client.patch(
                f"/internal/admin/products/variants/{product_variant_id}",
                headers=self._build_internal_headers(),
                json=payload,
            )
        except httpx.HTTPError as error:
            raise ApiGatewayUnavailableError("API Gateway is unavailable") from error

        self._ensure_success(response=response, expected_status_codes={200})

    async def archive_product_variant(self, product_variant_id: UUID) -> None:
        try:
            response = await self._http_client.delete(
                f"/internal/admin/products/variants/{product_variant_id}",
                headers=self._build_internal_headers(),
            )
        except httpx.HTTPError as error:
            raise ApiGatewayUnavailableError("API Gateway is unavailable") from error

        self._ensure_success(response=response, expected_status_codes={204})

    async def add_product_image(
        self, product_id: UUID, *, image_url: str, sort_order: int
    ) -> AdminProductImage:
        try:
            response = await self._http_client.post(
                f"/internal/admin/products/{product_id}/images",
                headers=self._build_internal_headers(),
                json={"image_url": image_url, "sort_order": sort_order},
            )
        except httpx.HTTPError as error:
            raise ApiGatewayUnavailableError("API Gateway is unavailable") from error
        self._ensure_success(response=response, expected_status_codes={201})
        try:
            return self._parse_admin_product_image(response.json())
        except (KeyError, TypeError, ValueError) as error:
            raise ApiGatewayResponseError(
                "API Gateway returned an invalid response"
            ) from error

    async def replace_product_image(
        self, image_id: UUID, *, image_url: str
    ) -> AdminProductImage:
        try:
            response = await self._http_client.patch(
                f"/internal/admin/products/product-images/{image_id}",
                headers=self._build_internal_headers(),
                json={"image_url": image_url},
            )
        except httpx.HTTPError as error:
            raise ApiGatewayUnavailableError("API Gateway is unavailable") from error
        self._ensure_success(response=response, expected_status_codes={200})
        try:
            return self._parse_admin_product_image(response.json())
        except (KeyError, TypeError, ValueError) as error:
            raise ApiGatewayResponseError(
                "API Gateway returned an invalid response"
            ) from error

    async def move_product_image(
        self, image_id: UUID, *, position: int
    ) -> AdminProductImage:
        try:
            response = await self._http_client.post(
                f"/internal/admin/products/product-images/{image_id}/move",
                headers=self._build_internal_headers(),
                json={"position": position},
            )
        except httpx.HTTPError as error:
            raise ApiGatewayUnavailableError("API Gateway is unavailable") from error
        self._ensure_success(response=response, expected_status_codes={200})
        try:
            return self._parse_admin_product_image(response.json())
        except (KeyError, TypeError, ValueError) as error:
            raise ApiGatewayResponseError(
                "API Gateway returned an invalid response"
            ) from error

    async def delete_product_image(self, image_id: UUID) -> None:
        try:
            response = await self._http_client.delete(
                f"/internal/admin/products/product-images/{image_id}",
                headers=self._build_internal_headers(),
            )
        except httpx.HTTPError as error:
            raise ApiGatewayUnavailableError("API Gateway is unavailable") from error
        self._ensure_success(response=response, expected_status_codes={204})

    async def add_product_variant_image(
        self,
        product_variant_id: UUID,
        *,
        image_url: str,
        sort_order: int,
    ) -> AdminProductImage:
        try:
            response = await self._http_client.post(
                f"/internal/admin/products/variants/{product_variant_id}/images",
                headers=self._build_internal_headers(),
                json={"image_url": image_url, "sort_order": sort_order},
            )
        except httpx.HTTPError as error:
            raise ApiGatewayUnavailableError("API Gateway is unavailable") from error

        self._ensure_success(response=response, expected_status_codes={201})
        return self._parse_admin_product_image(response.json())

    async def replace_product_variant_image(
        self,
        image_id: UUID,
        *,
        image_url: str,
    ) -> AdminProductImage:
        try:
            response = await self._http_client.patch(
                f"/internal/admin/products/variant-images/{image_id}",
                headers=self._build_internal_headers(),
                json={"image_url": image_url},
            )
        except httpx.HTTPError as error:
            raise ApiGatewayUnavailableError("API Gateway is unavailable") from error

        self._ensure_success(response=response, expected_status_codes={200})
        return self._parse_admin_product_image(response.json())

    async def move_product_variant_image(
        self,
        image_id: UUID,
        *,
        position: int,
    ) -> AdminProductImage:
        try:
            response = await self._http_client.post(
                f"/internal/admin/products/variant-images/{image_id}/move",
                headers=self._build_internal_headers(),
                json={"position": position},
            )
        except httpx.HTTPError as error:
            raise ApiGatewayUnavailableError("API Gateway is unavailable") from error

        self._ensure_success(response=response, expected_status_codes={200})
        return self._parse_admin_product_image(response.json())

    async def delete_product_variant_image(self, image_id: UUID) -> None:
        try:
            response = await self._http_client.delete(
                f"/internal/admin/products/variant-images/{image_id}",
                headers=self._build_internal_headers(),
            )
        except httpx.HTTPError as error:
            raise ApiGatewayUnavailableError("API Gateway is unavailable") from error

        self._ensure_success(response=response, expected_status_codes={204})

    async def create_product_variant(
        self,
        *,
        product_id: UUID,
        admin: AdminActor,
        sku: str,
        title: str,
        price_amount: int,
        cost_amount: int,
        stock_quantity: int,
        image_urls: tuple[str, ...],
    ) -> CreatedProductVariant:
        if not image_urls:
            raise ValueError("A product variant requires at least one image")

        payload = self._build_admin_payload(admin)
        payload.update(
            {
                "sku": sku,
                "title": title,
                "price_amount": price_amount,
                "cost_amount": cost_amount,
                "stock_quantity": stock_quantity,
                "currency": "EUR",
                "images": [
                    {"image_url": image_url, "sort_order": position}
                    for position, image_url in enumerate(image_urls)
                ],
            }
        )

        try:
            response = await self._http_client.post(
                f"/internal/admin/products/{product_id}/variants",
                headers=self._build_internal_headers(),
                json=payload,
            )
        except httpx.HTTPError as error:
            raise ApiGatewayUnavailableError("API Gateway is unavailable") from error

        self._ensure_success(response=response, expected_status_codes={201})
        try:
            return self._parse_created_product_variant(response.json())
        except (KeyError, TypeError, ValueError) as error:
            raise ApiGatewayResponseError(
                "API Gateway returned an invalid response",
            ) from error

    async def create_product(
        self,
        *,
        admin: AdminActor,
        slug: str,
        title: str,
        description: str | None,
        image_urls: tuple[str, ...],
    ) -> CreatedProduct:
        if not image_urls:
            raise ValueError("A product requires at least one image")

        payload = self._build_admin_payload(admin)
        payload.update(
            {
                "slug": slug,
                "title": title,
                "description": description,
                "images": [
                    {"image_url": image_url, "sort_order": position}
                    for position, image_url in enumerate(image_urls)
                ],
            }
        )

        try:
            response = await self._http_client.post(
                "/internal/admin/products",
                headers=self._build_internal_headers(),
                json=payload,
            )
        except httpx.HTTPError as error:
            raise ApiGatewayUnavailableError("API Gateway is unavailable") from error

        self._ensure_success(response=response, expected_status_codes={201})
        try:
            return self._parse_created_product(response.json())
        except (KeyError, TypeError, ValueError) as error:
            raise ApiGatewayResponseError(
                "API Gateway returned an invalid response",
            ) from error

    async def create_delivery_method(
        self,
        *,
        code: str,
        kind: str,
        title: str,
        description: str | None,
        price_amount: int,
    ) -> AdminDeliveryMethod:
        if kind not in {"pickup", "courier", "postal"}:
            raise ValueError("Unsupported delivery method kind")
        if price_amount < 0:
            raise ValueError("Delivery method price must not be negative")

        try:
            response = await self._http_client.post(
                "/internal/admin/delivery-methods",
                headers=self._build_internal_headers(),
                json={
                    "code": code,
                    "kind": kind,
                    "title": title,
                    "description": description,
                    "price_amount": price_amount,
                    "currency": "EUR",
                },
            )
        except httpx.HTTPError as error:
            raise ApiGatewayUnavailableError("API Gateway is unavailable") from error

        self._ensure_success(response=response, expected_status_codes={201})
        try:
            return self._parse_admin_delivery_method(response.json())
        except (KeyError, TypeError, ValueError) as error:
            raise ApiGatewayResponseError(
                "API Gateway returned an invalid response",
            ) from error

    async def list_delivery_methods(
        self,
        limit: int = 50,
        offset: int = 0,
        is_active: bool | None = None,
    ) -> tuple[AdminDeliveryMethod, ...]:
        if not 1 <= limit <= 100 or offset < 0:
            raise ValueError("Invalid delivery method pagination")

        params: dict[str, int | bool] = {"limit": limit, "offset": offset}
        if is_active is not None:
            params["is_active"] = is_active

        try:
            response = await self._http_client.get(
                "/internal/admin/delivery-methods",
                headers=self._build_internal_headers(),
                params=params,
            )
        except httpx.HTTPError as error:
            raise ApiGatewayUnavailableError("API Gateway is unavailable") from error

        self._ensure_success(response=response, expected_status_codes={200})
        try:
            payload = response.json()
            if not isinstance(payload, dict):
                raise TypeError("Response must be an object")

            items = payload["items"]
            if not isinstance(items, list):
                raise TypeError("Delivery methods must be a list")

            return tuple(self._parse_admin_delivery_method(item) for item in items)
        except (KeyError, TypeError, ValueError) as error:
            raise ApiGatewayResponseError(
                "API Gateway returned an invalid response",
            ) from error

    async def get_delivery_method(self, method_id: UUID) -> AdminDeliveryMethod:
        try:
            response = await self._http_client.get(
                f"/internal/admin/delivery-methods/{method_id}",
                headers=self._build_internal_headers(),
            )
        except httpx.HTTPError as error:
            raise ApiGatewayUnavailableError("API Gateway is unavailable") from error
        self._ensure_success(response=response, expected_status_codes={200})
        try:
            return self._parse_admin_delivery_method(response.json())
        except (KeyError, TypeError, ValueError) as error:
            raise ApiGatewayResponseError("Invalid delivery method response") from error

    async def update_delivery_method(
        self, method_id: UUID, changes: dict[str, object]
    ) -> AdminDeliveryMethod:
        if not changes or changes.keys() - {
            "code",
            "kind",
            "title",
            "description",
            "price_amount",
            "is_active",
        }:
            raise ValueError("Unsupported delivery method update")
        try:
            response = await self._http_client.patch(
                f"/internal/admin/delivery-methods/{method_id}",
                headers=self._build_internal_headers(),
                json=changes,
            )
        except httpx.HTTPError as error:
            raise ApiGatewayUnavailableError("API Gateway is unavailable") from error
        self._ensure_success(response=response, expected_status_codes={200})
        try:
            return self._parse_admin_delivery_method(response.json())
        except (KeyError, TypeError, ValueError) as error:
            raise ApiGatewayResponseError("Invalid delivery method response") from error

    async def archive_delivery_method(self, method_id: UUID) -> None:
        try:
            response = await self._http_client.delete(
                f"/internal/admin/delivery-methods/{method_id}",
                headers=self._build_internal_headers(),
            )
        except httpx.HTTPError as error:
            raise ApiGatewayUnavailableError("API Gateway is unavailable") from error
        self._ensure_success(response=response, expected_status_codes={204})

    async def accept_order(
        self,
        order_id: UUID,
        admin: AdminActor,
    ) -> AdminOrder:
        return await self._post_order_action(
            path=f"/internal/admin/orders/{order_id}/accept",
            admin=admin,
        )

    async def get_order_details(self, order_id: UUID) -> AdminOrderDetails:
        try:
            response = await self._http_client.get(
                f"/internal/admin/orders/{order_id}",
                headers=self._build_internal_headers(),
                params={"include_recipient_details": "true"},
            )
        except httpx.HTTPError as error:
            raise ApiGatewayUnavailableError("API Gateway is unavailable") from error

        self._ensure_success(response=response, expected_status_codes={200})

        try:
            return self._parse_admin_order_details(response.json())
        except (KeyError, TypeError, ValueError) as error:
            raise ApiGatewayResponseError(
                "API Gateway returned an invalid response",
            ) from error

    async def browse_orders(
        self,
        *,
        bucket: str | None = None,
        query: str | None = None,
        offset: int = 0,
        limit: int = 10,
    ) -> AdminOrderBrowsePage:
        if (bucket is None) == (query is None):
            raise ValueError("Specify exactly one of bucket or query")
        if offset < 0 or not 1 <= limit <= 20:
            raise ValueError("Invalid pagination")

        params: dict[str, str | int] = {"offset": offset, "limit": limit}
        if bucket is not None:
            params["bucket"] = bucket
        if query is not None:
            params["query"] = query
        try:
            response = await self._http_client.get(
                "/internal/admin/orders/browse",
                headers=self._build_internal_headers(),
                params=params,
            )
        except httpx.HTTPError as error:
            raise ApiGatewayUnavailableError("API Gateway is unavailable") from error

        self._ensure_success(response=response, expected_status_codes={200})
        try:
            payload = response.json()
            if not isinstance(payload, dict) or not isinstance(payload["items"], list):
                raise TypeError("Invalid order page")
            if not isinstance(payload["has_more"], bool):
                raise TypeError("Invalid pagination marker")
            items = []
            for item in payload["items"]:
                if not isinstance(item, dict):
                    raise TypeError("Invalid order summary")
                items.append(
                    AdminOrderSummary(
                        id=UUID(self._require_string(item["id"], "Order ID")),
                        status=self._require_string(item["status"], "Order status"),
                        delivery_status=self._require_string(
                            item["delivery_status"], "Delivery status"
                        ),
                        payment_method=self._require_string(
                            item["payment_method"], "Payment method"
                        ),
                        total_amount=self._require_non_negative_int(
                            item["total_amount"], "Order total"
                        ),
                        currency=self._require_string(item["currency"], "Currency"),
                        created_at=self._require_datetime(
                            item["created_at"], "Creation time"
                        ),
                    )
                )
            return AdminOrderBrowsePage(
                items=tuple(items), has_more=payload["has_more"]
            )
        except (KeyError, TypeError, ValueError) as error:
            raise ApiGatewayResponseError(
                "API Gateway returned an invalid response"
            ) from error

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

    async def update_order_delivery_status(
        self,
        order_id: UUID,
        admin: AdminActor,
        status: str,
        tracking_number: str | None = None,
    ) -> AdminDeliveryStatusUpdate:
        if status not in {"ready", "shipped", "delivered"}:
            raise ValueError("Unsupported delivery status")
        if tracking_number is not None and (
            status not in {"shipped", "delivered"}
            or not 1 <= len(tracking_number) <= 128
        ):
            raise ValueError("Invalid tracking number")

        payload = self._build_admin_payload(admin)
        payload["status"] = status
        if tracking_number is not None:
            payload["tracking_number"] = tracking_number
        try:
            response = await self._http_client.patch(
                f"/internal/admin/orders/{order_id}/delivery",
                headers=self._build_internal_headers(),
                json=payload,
            )
        except httpx.HTTPError as error:
            raise ApiGatewayUnavailableError("API Gateway is unavailable") from error

        if response.status_code == 409:
            raise ApiGatewayConflictError("Delivery status changed")
        self._ensure_success(response=response, expected_status_codes={200})

        try:
            result = response.json()
            if not isinstance(result, dict):
                raise TypeError("Delivery update must be an object")
            updated = AdminDeliveryStatusUpdate(
                order_id=UUID(self._require_string(result["order_id"], "Order ID")),
                order_status=self._require_string(
                    result["order_status"], "Order status"
                ),
                delivery_status=self._require_string(
                    result["delivery_status"], "Delivery status"
                ),
            )
            if updated.order_id != order_id or updated.delivery_status != status:
                raise ValueError("Delivery update does not match the request")
            return updated
        except (KeyError, TypeError, ValueError) as error:
            raise ApiGatewayResponseError(
                "API Gateway returned an invalid response"
            ) from error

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
            created_at=cls._require_datetime(
                raw_order["created_at"],
                "Order creation time",
            ),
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
    def _parse_analytics_overview(cls, payload: object) -> AnalyticsOverview:
        if not isinstance(payload, dict):
            raise TypeError("Response must be an object")

        money = payload["money"]
        top_variants = payload["top_variants"]
        low_stock_variants = payload["low_stock_variants"]
        if not all(
            isinstance(value, list)
            for value in (money, top_variants, low_stock_variants)
        ):
            raise TypeError("Analytics collections must be lists")

        return AnalyticsOverview(
            period_start=cls._require_datetime(payload["period_start"], "Period start"),
            period_end=cls._require_datetime(payload["period_end"], "Period end"),
            orders_created_count=cls._require_non_negative_int(
                payload["orders_created_count"], "Created orders count"
            ),
            orders_canceled_count=cls._require_non_negative_int(
                payload["orders_canceled_count"], "Canceled orders count"
            ),
            pending_review_count=cls._require_non_negative_int(
                payload["pending_review_count"], "Pending review count"
            ),
            awaiting_payment_count=cls._require_non_negative_int(
                payload["awaiting_payment_count"], "Awaiting payment count"
            ),
            money=tuple(cls._parse_analytics_money(item) for item in money),
            top_variants=tuple(
                cls._parse_analytics_top_variant(item) for item in top_variants
            ),
            low_stock_variants=tuple(
                cls._parse_analytics_low_stock_variant(item)
                for item in low_stock_variants
            ),
        )

    @classmethod
    def _parse_analytics_money(cls, payload: object) -> AnalyticsMoneySummary:
        if not isinstance(payload, dict):
            raise TypeError("Money summary must be an object")
        return AnalyticsMoneySummary(
            currency=cls._require_string(payload["currency"], "Currency"),
            paid_amount=cls._require_non_negative_int(
                payload["paid_amount"], "Paid amount"
            ),
            items_revenue_amount=cls._require_non_negative_int(
                payload["items_revenue_amount"], "Items revenue"
            ),
            items_cost_amount=cls._require_non_negative_int(
                payload["items_cost_amount"], "Items cost"
            ),
            items_profit_amount=cls._require_int(
                payload["items_profit_amount"], "Items profit"
            ),
            paid_orders_count=cls._require_non_negative_int(
                payload["paid_orders_count"], "Paid orders count"
            ),
        )

    @classmethod
    def _parse_analytics_top_variant(cls, payload: object) -> AnalyticsTopVariant:
        if not isinstance(payload, dict):
            raise TypeError("Top variant must be an object")
        return AnalyticsTopVariant(
            sku=cls._require_string(payload["sku"], "SKU"),
            product_title=cls._require_string(
                payload["product_title"], "Product title"
            ),
            variant_title=cls._require_string(
                payload["variant_title"], "Variant title"
            ),
            quantity=cls._require_positive_int(payload["quantity"], "Quantity"),
            revenue_amount=cls._require_non_negative_int(
                payload["revenue_amount"], "Revenue"
            ),
            cost_amount=cls._require_non_negative_int(payload["cost_amount"], "Cost"),
            currency=cls._require_string(payload["currency"], "Currency"),
        )

    @classmethod
    def _parse_analytics_low_stock_variant(
        cls,
        payload: object,
    ) -> AnalyticsLowStockVariant:
        if not isinstance(payload, dict):
            raise TypeError("Low-stock variant must be an object")
        return AnalyticsLowStockVariant(
            sku=cls._require_string(payload["sku"], "SKU"),
            product_title=cls._require_string(
                payload["product_title"], "Product title"
            ),
            variant_title=cls._require_string(
                payload["variant_title"], "Variant title"
            ),
            stock_quantity=cls._require_non_negative_int(
                payload["stock_quantity"], "Stock quantity"
            ),
            reserved_quantity=cls._require_non_negative_int(
                payload["reserved_quantity"], "Reserved quantity"
            ),
            available_quantity=cls._require_non_negative_int(
                payload["available_quantity"], "Available quantity"
            ),
        )

    @classmethod
    def _parse_admin_product_summary(cls, payload: object) -> AdminProductSummary:
        if not isinstance(payload, dict):
            raise TypeError("Product must be an object")

        is_active = payload["is_active"]
        if not isinstance(is_active, bool):
            raise TypeError("Product active status must be a boolean")

        return AdminProductSummary(
            id=UUID(cls._require_string(payload["id"], "Product ID")),
            title=cls._require_string(payload["title"], "Product title"),
            is_active=is_active,
        )

    @classmethod
    def _parse_admin_product_details(cls, payload: object) -> AdminProductDetails:
        if not isinstance(payload, dict):
            raise TypeError("Product must be an object")

        description = payload["description"]
        if description is not None and not isinstance(description, str):
            raise TypeError("Product description must be a string or null")

        is_active = payload["is_active"]
        if not isinstance(is_active, bool):
            raise TypeError("Product active status must be a boolean")

        images = payload["images"]
        variants = payload["variants"]
        if not isinstance(images, list) or not isinstance(variants, list):
            raise TypeError("Product images and variants must be lists")

        parsed_images: list[AdminProductImage] = []
        for image in images:
            parsed_images.append(cls._parse_admin_product_image(image))

        parsed_variants = [
            cls._parse_admin_product_variant(variant) for variant in variants
        ]

        return AdminProductDetails(
            id=UUID(cls._require_string(payload["id"], "Product ID")),
            slug=cls._require_string(payload["slug"], "Product slug"),
            title=cls._require_string(payload["title"], "Product title"),
            description=description,
            sort_order=cls._require_non_negative_int(
                payload["sort_order"], "Product sort order"
            ),
            is_active=is_active,
            images=tuple(parsed_images),
            variants=tuple(parsed_variants),
        )

    @classmethod
    def _parse_admin_product_variant(
        cls,
        payload: object,
    ) -> AdminProductVariantSummary:
        if not isinstance(payload, dict):
            raise TypeError("Product variant must be an object")

        is_active = payload["is_active"]
        if not isinstance(is_active, bool):
            raise TypeError("Product variant active status must be a boolean")

        images = payload["images"]
        if not isinstance(images, list):
            raise TypeError("Product variant images must be a list")

        parsed_images: list[AdminProductImage] = []
        for image in images:
            parsed_images.append(cls._parse_admin_product_image(image))

        return AdminProductVariantSummary(
            id=UUID(cls._require_string(payload["id"], "Product variant ID")),
            product_id=UUID(cls._require_string(payload["product_id"], "Product ID")),
            title=cls._require_string(payload["title"], "Product variant title"),
            sku=cls._require_string(payload["sku"], "Product variant SKU"),
            price_amount=cls._require_positive_int(
                payload["price_amount"], "Product variant price"
            ),
            cost_amount=cls._require_non_negative_int(
                payload["cost_amount"], "Product variant cost"
            ),
            currency=cls._require_string(
                payload["currency"], "Product variant currency"
            ),
            stock_quantity=cls._require_non_negative_int(
                payload["stock_quantity"], "Product variant stock"
            ),
            reserved_quantity=cls._require_non_negative_int(
                payload["reserved_quantity"], "Product variant reserved quantity"
            ),
            available_quantity=cls._require_non_negative_int(
                payload["available_quantity"], "Product variant availability"
            ),
            is_active=is_active,
            images=tuple(parsed_images),
        )

    @classmethod
    def _parse_admin_product_image(cls, payload: object) -> AdminProductImage:
        if not isinstance(payload, dict):
            raise TypeError("Product image must be an object")
        return AdminProductImage(
            id=UUID(cls._require_string(payload["id"], "Product image ID")),
            image_url=cls._require_string(payload["image_url"], "Product image URL"),
            sort_order=cls._require_non_negative_int(
                payload["sort_order"], "Product image sort order"
            ),
        )

    @classmethod
    def _parse_created_product_variant(
        cls,
        payload: object,
    ) -> CreatedProductVariant:
        if not isinstance(payload, dict):
            raise TypeError("Response must be an object")

        raw_variant = payload["variant"]
        raw_images = payload["images"]
        if not isinstance(raw_variant, dict):
            raise TypeError("Product variant must be an object")
        if not isinstance(raw_images, list):
            raise TypeError("Variant images must be a list")

        image_urls: list[str] = []
        for image in raw_images:
            if not isinstance(image, dict):
                raise TypeError("Variant image must be an object")
            image_urls.append(cls._require_string(image["image_url"], "Image URL"))

        return CreatedProductVariant(
            id=UUID(cls._require_string(raw_variant["id"], "Product variant ID")),
            product_id=UUID(
                cls._require_string(raw_variant["product_id"], "Product ID")
            ),
            sku=cls._require_string(raw_variant["sku"], "SKU"),
            title=cls._require_string(raw_variant["title"], "Product variant title"),
            price_amount=cls._require_positive_int(
                raw_variant["price_amount"], "Product variant price"
            ),
            cost_amount=cls._require_non_negative_int(
                raw_variant["cost_amount"], "Product variant cost"
            ),
            stock_quantity=cls._require_non_negative_int(
                raw_variant["stock_quantity"], "Product variant stock"
            ),
            currency=cls._require_string(raw_variant["currency"], "Currency"),
            image_urls=tuple(image_urls),
        )

    @classmethod
    def _parse_created_product(cls, payload: object) -> CreatedProduct:
        if not isinstance(payload, dict):
            raise TypeError("Response must be an object")

        raw_product = payload["product"]
        raw_images = payload["product_images"]
        if not isinstance(raw_product, dict):
            raise TypeError("Product must be an object")
        if not isinstance(raw_images, list):
            raise TypeError("Product images must be a list")

        image_urls: list[str] = []
        for image in raw_images:
            if not isinstance(image, dict):
                raise TypeError("Product image must be an object")
            image_urls.append(cls._require_string(image["image_url"], "Image URL"))

        return CreatedProduct(
            id=UUID(cls._require_string(raw_product["id"], "Product ID")),
            slug=cls._require_string(raw_product["slug"], "Product slug"),
            title=cls._require_string(raw_product["title"], "Product title"),
            image_urls=tuple(image_urls),
        )

    @classmethod
    def _parse_admin_delivery_method(cls, payload: object) -> AdminDeliveryMethod:
        if not isinstance(payload, dict):
            raise TypeError("Delivery method must be an object")

        description = payload["description"]
        if description is not None and not isinstance(description, str):
            raise TypeError("Delivery method description must be a string or null")

        is_active = payload["is_active"]
        if not isinstance(is_active, bool):
            raise TypeError("Delivery method active status must be a boolean")

        kind = cls._require_string(payload["kind"], "Delivery method kind")
        if kind not in {"pickup", "courier", "postal"}:
            raise ValueError("Unsupported delivery method kind")

        return AdminDeliveryMethod(
            id=UUID(cls._require_string(payload["id"], "Delivery method ID")),
            code=cls._require_string(payload["code"], "Delivery method code"),
            kind=kind,
            title=cls._require_string(payload["title"], "Delivery method title"),
            description=description,
            price_amount=cls._require_non_negative_int(
                payload["price_amount"],
                "Delivery method price",
            ),
            currency=cls._require_string(
                payload["currency"], "Delivery method currency"
            ),
            is_active=is_active,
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

    @classmethod
    def _parse_admin_order_details(cls, payload: object) -> AdminOrderDetails:
        if not isinstance(payload, dict):
            raise TypeError("Response must be an object")

        raw_delivery = payload["delivery"]
        if not isinstance(raw_delivery, dict):
            raise TypeError("Delivery must be an object")

        raw_items = payload["items"]
        if not isinstance(raw_items, list):
            raise TypeError("Order items must be a list")

        raw_payment = payload["payment"]
        if raw_payment is not None and not isinstance(raw_payment, dict):
            raise TypeError("Payment must be an object or null")

        return AdminOrderDetails(
            id=UUID(cls._require_string(payload["id"], "Order ID")),
            status=cls._require_string(payload["status"], "Order status"),
            payment_method=cls._require_string(
                payload["payment_method"], "Payment method"
            ),
            payment_status=(
                cls._require_string(raw_payment["status"], "Payment status")
                if raw_payment is not None
                else None
            ),
            total_amount=cls._require_positive_int(
                payload["total_amount"], "Order total"
            ),
            currency=cls._require_string(payload["currency"], "Order currency"),
            created_at=cls._require_datetime(
                payload["created_at"],
                "Order creation time",
            ),
            delivery_title=cls._require_string(
                raw_delivery["method_title"], "Delivery title"
            ),
            delivery_kind=cls._require_string(
                raw_delivery["method_kind"], "Delivery kind"
            ),
            delivery_status=cls._require_string(
                raw_delivery["status"], "Delivery status"
            ),
            tracking_number=cls._optional_string(
                raw_delivery["tracking_number"], "Tracking number"
            ),
            recipient_name=cls._optional_string(
                raw_delivery["recipient_name"], "Recipient name"
            ),
            recipient_phone=cls._optional_string(
                raw_delivery["recipient_phone"], "Recipient phone"
            ),
            address=cls._optional_string(raw_delivery["address"], "Address"),
            items=tuple(
                cls._parse_pending_review_order_item(item) for item in raw_items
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

    @staticmethod
    def _require_non_negative_int(value: object, label: str) -> int:
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            raise TypeError(f"{label} must be a non-negative integer")

        return value

    @staticmethod
    def _require_int(value: object, label: str) -> int:
        if not isinstance(value, int) or isinstance(value, bool):
            raise TypeError(f"{label} must be an integer")

        return value

    @staticmethod
    def _optional_string(value: object, label: str) -> str | None:
        if value is None:
            return None

        return ApiGatewayClient._require_string(value, label)

    @staticmethod
    def _require_datetime(value: object, label: str) -> datetime:
        if not isinstance(value, str):
            raise TypeError(f"{label} must be an ISO 8601 string")

        parsed_value = datetime.fromisoformat(value)
        if parsed_value.tzinfo is None:
            raise ValueError(f"{label} must include a timezone")

        return parsed_value
