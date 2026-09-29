import asyncio
import json
from datetime import UTC, datetime
from uuid import UUID

import httpx
import pytest

from app.clients.api_gateway import (
    INTERNAL_SECRET_HEADER,
    AdminActor,
    ApiGatewayAuthenticationError,
    ApiGatewayClient,
    ApiGatewayConflictError,
    ApiGatewayResponseError,
    ApiGatewayUnavailableError,
)


def build_admin_actor() -> AdminActor:
    return AdminActor(
        telegram_user_id=123,
        telegram_username="mark_admin",
        first_name="Mark",
        last_name=None,
        language_code="ru",
    )


def test_browse_orders_uses_internal_auth_and_parses_page() -> None:
    async def scenario() -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            assert request.headers[INTERNAL_SECRET_HEADER] == "test-internal-secret"
            assert request.url.path == "/internal/admin/orders/browse"
            assert request.url.params["bucket"] == "paid"
            assert request.url.params["offset"] == "10"
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "id": "00000000-0000-0000-0000-000000000040",
                            "status": "paid",
                            "delivery_status": "ready",
                            "payment_method": "cash",
                            "total_amount": 2500,
                            "currency": "EUR",
                            "created_at": "2030-01-01T12:00:00Z",
                        }
                    ],
                    "has_more": True,
                },
            )

        async with httpx.AsyncClient(
            base_url="http://api.local:8000", transport=httpx.MockTransport(handler)
        ) as http_client:
            client = ApiGatewayClient(http_client, "test-internal-secret")
            page = await client.browse_orders(bucket="paid", offset=10)
        assert page.items[0].id == UUID("00000000-0000-0000-0000-000000000040")
        assert page.has_more is True

    asyncio.run(scenario())


def test_create_access_code_sends_protected_request() -> None:
    async def scenario() -> None:
        received_request: httpx.Request | None = None

        async def handler(request: httpx.Request) -> httpx.Response:
            nonlocal received_request
            received_request = request

            return httpx.Response(
                status_code=201,
                json={
                    "id": "00000000-0000-0000-0000-000000000001",
                    "access_code": "ABCD-EFGH-JKLM-NPQR-STUV",
                    "status": "active",
                    "expires_at": "2030-01-08T00:00:00Z",
                },
            )

        async with httpx.AsyncClient(
            base_url="http://api.local:8000",
            transport=httpx.MockTransport(handler),
        ) as http_client:
            client = ApiGatewayClient(
                http_client=http_client,
                internal_api_secret="test-internal-secret",
            )
            issued_code = await client.create_access_code(
                admin=build_admin_actor(),
                expires_in_days=7,
                request_id=UUID("00000000-0000-0000-0000-000000000001"),
            )

        assert issued_code.id == UUID("00000000-0000-0000-0000-000000000001")
        assert issued_code.access_code == "ABCD-EFGH-JKLM-NPQR-STUV"
        assert issued_code.expires_at == datetime(2030, 1, 8, tzinfo=UTC)

        assert received_request is not None
        assert received_request.method == "POST"
        assert (
            str(received_request.url)
            == "http://api.local:8000/internal/admin/access-codes"
        )
        assert (
            received_request.headers[INTERNAL_SECRET_HEADER] == "test-internal-secret"
        )
        assert json.loads(received_request.content) == {
            "admin": {
                "telegram_user_id": 123,
                "telegram_username": "mark_admin",
                "first_name": "Mark",
                "last_name": None,
                "language_code": "ru",
            },
            "expires_in_days": 7,
            "request_id": "00000000-0000-0000-0000-000000000001",
        }

    asyncio.run(scenario())


def test_get_order_details_requests_recipient_data_for_admin_card() -> None:
    async def scenario() -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            assert request.url.params["include_recipient_details"] == "true"
            return httpx.Response(
                200,
                json={
                    "id": "00000000-0000-0000-0000-000000000040",
                    "status": "pending_review",
                    "payment_method": "cash",
                    "payment": None,
                    "total_amount": 262300,
                    "currency": "EUR",
                    "created_at": "2030-01-01T12:00:00Z",
                    "delivery": {
                        "method_title": "Courier delivery",
                        "method_kind": "courier",
                        "status": "pending",
                        "tracking_number": None,
                        "recipient_name": "Anna Customer",
                        "recipient_phone": "+49123456789",
                        "address": "Main street 1",
                    },
                    "items": [
                        {
                            "product_title": "Pod device",
                            "variant_title": "Mango, 20 mg",
                            "quantity": 2,
                        }
                    ],
                },
            )

        async with httpx.AsyncClient(
            base_url="http://api.local:8000",
            transport=httpx.MockTransport(handler),
        ) as http_client:
            client = ApiGatewayClient(
                http_client=http_client,
                internal_api_secret="test-internal-secret",
            )
            details = await client.get_order_details(
                UUID("00000000-0000-0000-0000-000000000040")
            )

        assert details.recipient_phone == "+49123456789"
        assert details.created_at == datetime(2030, 1, 1, 12, 0, tzinfo=UTC)
        assert details.address == "Main street 1"
        assert details.delivery_kind == "courier"
        assert details.items[0].quantity == 2

    asyncio.run(scenario())


def test_update_order_delivery_status_uses_internal_api_and_admin_actor() -> None:
    async def scenario() -> None:
        order_id = UUID("00000000-0000-0000-0000-000000000040")

        async def handler(request: httpx.Request) -> httpx.Response:
            assert request.method == "PATCH"
            assert request.url.path == f"/internal/admin/orders/{order_id}/delivery"
            assert request.headers[INTERNAL_SECRET_HEADER] == "test-internal-secret"
            payload = json.loads(request.content)
            assert payload["status"] == "ready"
            assert payload["admin"]["telegram_user_id"] == 123
            return httpx.Response(
                200,
                json={
                    "order_id": str(order_id),
                    "order_status": "paid",
                    "delivery_status": "ready",
                    "tracking_number": None,
                    "shipped_at": None,
                    "delivered_at": None,
                    "updated_by_user_id": None,
                },
            )

        async with httpx.AsyncClient(
            base_url="http://api.local:8000",
            transport=httpx.MockTransport(handler),
        ) as http_client:
            client = ApiGatewayClient(http_client, "test-internal-secret")
            result = await client.update_order_delivery_status(
                order_id, build_admin_actor(), "ready"
            )

        assert result.order_id == order_id
        assert result.delivery_status == "ready"

    asyncio.run(scenario())


def test_update_order_delivery_status_reports_conflict() -> None:
    async def scenario() -> None:
        async def handler(_: httpx.Request) -> httpx.Response:
            return httpx.Response(409)

        async with httpx.AsyncClient(
            base_url="http://api.local:8000",
            transport=httpx.MockTransport(handler),
        ) as http_client:
            client = ApiGatewayClient(http_client, "test-internal-secret")
            with pytest.raises(ApiGatewayConflictError):
                await client.update_order_delivery_status(
                    UUID("00000000-0000-0000-0000-000000000040"),
                    build_admin_actor(),
                    "delivered",
                )

    asyncio.run(scenario())


def test_update_order_delivery_status_sends_tracking_number() -> None:
    async def scenario() -> None:
        order_id = UUID("00000000-0000-0000-0000-000000000040")

        async def handler(request: httpx.Request) -> httpx.Response:
            payload = json.loads(request.content)
            assert payload["status"] == "shipped"
            assert payload["tracking_number"] == "TRACK-123"
            return httpx.Response(
                200,
                json={
                    "order_id": str(order_id),
                    "order_status": "paid",
                    "delivery_status": "shipped",
                },
            )

        async with httpx.AsyncClient(
            base_url="http://api.local:8000", transport=httpx.MockTransport(handler)
        ) as http_client:
            client = ApiGatewayClient(http_client, "test-internal-secret")
            result = await client.update_order_delivery_status(
                order_id, build_admin_actor(), "shipped", tracking_number="TRACK-123"
            )
        assert result.delivery_status == "shipped"

    asyncio.run(scenario())


def test_revoke_access_code_sends_actor_and_parses_result() -> None:
    async def scenario() -> None:
        code_id = UUID("00000000-0000-0000-0000-000000000002")

        async def handler(request: httpx.Request) -> httpx.Response:
            assert request.method == "POST"
            assert request.url.path == f"/internal/admin/access-codes/{code_id}/revoke"
            assert json.loads(request.content)["admin"]["telegram_user_id"] == 123
            return httpx.Response(
                200,
                json={
                    "id": str(code_id),
                    "status": "revoked",
                    "created_at": "2030-01-01T00:00:00Z",
                    "expires_at": "2030-01-08T00:00:00Z",
                    "redeemed_at": None,
                    "revoked_at": "2030-01-02T00:00:00Z",
                    "redeemed_by_telegram_user_id": None,
                },
            )

        async with httpx.AsyncClient(
            base_url="http://api.local:8000", transport=httpx.MockTransport(handler)
        ) as http_client:
            client = ApiGatewayClient(http_client, "test-internal-secret")
            record = await client.revoke_access_code(code_id, build_admin_actor())
        assert record.id == code_id
        assert record.status == "revoked"

    asyncio.run(scenario())


def test_delivery_method_archive_and_restore_requests() -> None:
    async def scenario() -> None:
        method_id = UUID("00000000-0000-0000-0000-000000000080")

        async def handler(request: httpx.Request) -> httpx.Response:
            assert request.url.path == f"/internal/admin/delivery-methods/{method_id}"
            assert request.headers[INTERNAL_SECRET_HEADER] == "test-internal-secret"
            if request.method == "DELETE":
                return httpx.Response(204)
            assert request.method == "PATCH"
            assert json.loads(request.content) == {"is_active": True}
            return httpx.Response(
                200,
                json={
                    "id": str(method_id),
                    "code": "pickup-store",
                    "kind": "pickup",
                    "title": "Store pickup",
                    "description": None,
                    "price_amount": 0,
                    "currency": "EUR",
                    "is_active": True,
                },
            )

        async with httpx.AsyncClient(
            base_url="http://api.local:8000", transport=httpx.MockTransport(handler)
        ) as http_client:
            client = ApiGatewayClient(http_client, "test-internal-secret")
            await client.archive_delivery_method(method_id)
            restored = await client.update_delivery_method(
                method_id, {"is_active": True}
            )
        assert restored.is_active is True

    asyncio.run(scenario())


def test_monthly_audit_download_uses_internal_auth() -> None:
    async def scenario() -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            assert request.url.path == "/internal/admin/analytics/monthly-audit.csv"
            assert request.url.params["year"] == "2030"
            assert request.url.params["month"] == "3"
            assert request.headers[INTERNAL_SECRET_HEADER] == "test-internal-secret"
            return httpx.Response(
                200,
                headers={"content-type": "text/csv; charset=utf-8"},
                content=b"order_id,paid_amount_minor\r\n123,2500\r\n",
            )

        async with httpx.AsyncClient(
            base_url="http://api.local:8000", transport=httpx.MockTransport(handler)
        ) as http_client:
            client = ApiGatewayClient(http_client, "test-internal-secret")
            report = await client.download_monthly_audit(year=2030, month=3)
        assert b"123,2500" in report

    asyncio.run(scenario())


def test_create_access_code_rejects_invalid_internal_secret() -> None:
    async def scenario() -> None:
        async def handler(_: httpx.Request) -> httpx.Response:
            return httpx.Response(status_code=401)

        async with httpx.AsyncClient(
            base_url="http://api.local:8000",
            transport=httpx.MockTransport(handler),
        ) as http_client:
            client = ApiGatewayClient(
                http_client=http_client,
                internal_api_secret="invalid-secret",
            )

            with pytest.raises(ApiGatewayAuthenticationError):
                await client.create_access_code(admin=build_admin_actor())

    asyncio.run(scenario())


def test_create_access_code_handles_unavailable_api() -> None:
    async def scenario() -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("Connection failed", request=request)

        async with httpx.AsyncClient(
            base_url="http://api.local:8000",
            transport=httpx.MockTransport(handler),
        ) as http_client:
            client = ApiGatewayClient(
                http_client=http_client,
                internal_api_secret="test-internal-secret",
            )

            with pytest.raises(ApiGatewayUnavailableError):
                await client.create_access_code(admin=build_admin_actor())

    asyncio.run(scenario())


def test_create_access_code_rejects_invalid_api_response() -> None:
    async def scenario() -> None:
        async def handler(_: httpx.Request) -> httpx.Response:
            return httpx.Response(
                status_code=201,
                json={
                    "id": "not-a-uuid",
                    "access_code": "",
                    "expires_at": "invalid-date",
                },
            )

        async with httpx.AsyncClient(
            base_url="http://api.local:8000",
            transport=httpx.MockTransport(handler),
        ) as http_client:
            client = ApiGatewayClient(
                http_client=http_client,
                internal_api_secret="test-internal-secret",
            )

            with pytest.raises(ApiGatewayResponseError):
                await client.create_access_code(admin=build_admin_actor())

    asyncio.run(scenario())


def test_get_analytics_overview_sends_internal_request() -> None:
    async def scenario() -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            assert request.headers[INTERNAL_SECRET_HEADER] == "test-internal-secret"
            assert request.url.path == "/internal/admin/analytics/overview"
            assert request.url.params["period_start"] == "2030-01-01T00:00:00+00:00"
            return httpx.Response(
                200,
                json={
                    "period_start": "2030-01-01T00:00:00Z",
                    "period_end": "2030-02-01T00:00:00Z",
                    "orders_created_count": 8,
                    "orders_canceled_count": 1,
                    "pending_review_count": 2,
                    "awaiting_payment_count": 3,
                    "money": [
                        {
                            "currency": "EUR",
                            "paid_amount": 12000,
                            "items_revenue_amount": 10000,
                            "items_cost_amount": 6500,
                            "items_profit_amount": 3500,
                            "paid_orders_count": 4,
                        }
                    ],
                    "top_variants": [],
                    "low_stock_variants": [],
                },
            )

        async with httpx.AsyncClient(
            base_url="http://api.local:8000",
            transport=httpx.MockTransport(handler),
        ) as http_client:
            client = ApiGatewayClient(
                http_client=http_client,
                internal_api_secret="test-internal-secret",
            )
            overview = await client.get_analytics_overview(
                period_start=datetime(2030, 1, 1, tzinfo=UTC),
                period_end=datetime(2030, 2, 1, tzinfo=UTC),
            )

        assert overview.money[0].items_profit_amount == 3500
        assert overview.money[0].paid_orders_count == 4

    asyncio.run(scenario())


def test_list_products_returns_safe_summaries() -> None:
    async def scenario() -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            assert request.url.path == "/internal/admin/products"
            assert request.url.params == httpx.QueryParams(
                {"limit": "50", "offset": "0", "recent_first": "false"}
            )
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "id": "00000000-0000-0000-0000-000000000010",
                            "title": "Pod device",
                            "is_active": True,
                        },
                    ],
                    "limit": 50,
                    "offset": 0,
                },
            )

        async with httpx.AsyncClient(
            base_url="http://api.local:8000",
            transport=httpx.MockTransport(handler),
        ) as http_client:
            client = ApiGatewayClient(
                http_client=http_client,
                internal_api_secret="test-internal-secret",
            )
            products = await client.list_products()

        assert len(products) == 1
        assert products[0].id == UUID("00000000-0000-0000-0000-000000000010")
        assert products[0].title == "Pod device"

    asyncio.run(scenario())


def build_admin_product_details_payload() -> dict[str, object]:
    return {
        "id": "00000000-0000-0000-0000-000000000010",
        "slug": "the-great-gatsby",
        "title": "The Great Gatsby",
        "description": "A novel",
        "sort_order": 0,
        "is_active": True,
        "images": [
            {
                "id": "00000000-0000-0000-0000-000000000011",
                "image_url": "https://images.example/catalog/gatsby.webp",
                "sort_order": 0,
            }
        ],
        "variants": [
            {
                "id": "00000000-0000-0000-0000-000000000012",
                "product_id": "00000000-0000-0000-0000-000000000010",
                "sku": "GATSBY-HC",
                "title": "Hardcover",
                "price_amount": 1999,
                "cost_amount": 900,
                "currency": "EUR",
                "stock_quantity": 8,
                "reserved_quantity": 1,
                "available_quantity": 7,
                "is_active": True,
                "images": [],
            }
        ],
    }


def test_product_management_requests_use_protected_api() -> None:
    async def scenario() -> None:
        product_id = UUID("00000000-0000-0000-0000-000000000010")

        async def handler(request: httpx.Request) -> httpx.Response:
            assert request.headers[INTERNAL_SECRET_HEADER] == "test-internal-secret"
            assert request.url.path == f"/internal/admin/products/{product_id}"
            if request.method == "GET":
                return httpx.Response(200, json=build_admin_product_details_payload())
            if request.method == "PATCH":
                assert json.loads(request.content) == {"title": "The New Gatsby"}
                payload = build_admin_product_details_payload()
                payload["title"] = "The New Gatsby"
                return httpx.Response(200, json=payload)
            if request.method == "DELETE":
                return httpx.Response(204)
            raise AssertionError(f"Unexpected method: {request.method}")

        async with httpx.AsyncClient(
            base_url="http://api.local:8000",
            transport=httpx.MockTransport(handler),
        ) as http_client:
            client = ApiGatewayClient(
                http_client=http_client,
                internal_api_secret="test-internal-secret",
            )
            product = await client.get_product(product_id)
            updated_product = await client.update_product(
                product_id,
                title="The New Gatsby",
            )
            await client.archive_product(product_id)

        assert product.variants[0].available_quantity == 7
        assert updated_product.title == "The New Gatsby"

    asyncio.run(scenario())


def test_product_lookup_by_slug_and_image_mutations() -> None:
    async def scenario() -> None:
        product_id = UUID("00000000-0000-0000-0000-000000000010")
        image_id = UUID("00000000-0000-0000-0000-000000000011")
        image_payload = {
            "id": str(image_id),
            "image_url": "https://images.example/new.webp",
            "sort_order": 0,
        }

        async def handler(request: httpx.Request) -> httpx.Response:
            assert request.headers[INTERNAL_SECRET_HEADER] == "test-internal-secret"
            if request.url.path == "/internal/admin/products/by-slug/missing":
                return httpx.Response(404)
            if request.url.path == "/internal/admin/products/by-slug/the-great-gatsby":
                return httpx.Response(200, json=build_admin_product_details_payload())
            if request.url.path == f"/internal/admin/products/{product_id}/images":
                assert request.method == "POST"
                return httpx.Response(201, json=image_payload)
            if (
                request.url.path
                == f"/internal/admin/products/product-images/{image_id}"
            ):
                if request.method == "DELETE":
                    return httpx.Response(204)
                assert request.method == "PATCH"
                return httpx.Response(200, json=image_payload)
            if (
                request.url.path
                == f"/internal/admin/products/product-images/{image_id}/move"
            ):
                assert request.method == "POST"
                return httpx.Response(200, json=image_payload)
            raise AssertionError(
                f"Unexpected request: {request.method} {request.url.path}"
            )

        async with httpx.AsyncClient(
            base_url="http://api.local:8000", transport=httpx.MockTransport(handler)
        ) as http_client:
            client = ApiGatewayClient(
                http_client=http_client, internal_api_secret="test-internal-secret"
            )
            assert await client.get_product_by_slug("missing") is None
            assert (
                await client.get_product_by_slug("the-great-gatsby")
            ).id == product_id
            assert (
                await client.add_product_image(
                    product_id, image_url=image_payload["image_url"], sort_order=0
                )
            ).id == image_id
            assert (
                await client.replace_product_image(
                    image_id, image_url=image_payload["image_url"]
                )
            ).id == image_id
            assert (
                await client.move_product_image(image_id, position=0)
            ).id == image_id
            await client.delete_product_image(image_id)

    asyncio.run(scenario())


def test_product_variant_management_requests_use_protected_api() -> None:
    async def scenario() -> None:
        variant_id = UUID("00000000-0000-0000-0000-000000000012")

        async def handler(request: httpx.Request) -> httpx.Response:
            assert request.headers[INTERNAL_SECRET_HEADER] == "test-internal-secret"
            assert request.url.path == f"/internal/admin/products/variants/{variant_id}"
            payload = build_admin_product_details_payload()["variants"][0]
            assert isinstance(payload, dict)
            if request.method == "GET":
                return httpx.Response(200, json=payload)
            if request.method == "PATCH":
                assert json.loads(request.content) == {
                    "admin": {
                        "telegram_user_id": 123,
                        "telegram_username": "mark_admin",
                        "first_name": "Mark",
                        "last_name": None,
                        "language_code": "ru",
                    },
                    "stock_quantity": 12,
                    "stock_adjustment_reason": "Inventory delivery",
                }
                return httpx.Response(200, json=payload)
            if request.method == "DELETE":
                return httpx.Response(204)
            raise AssertionError(f"Unexpected method: {request.method}")

        async with httpx.AsyncClient(
            base_url="http://api.local:8000",
            transport=httpx.MockTransport(handler),
        ) as http_client:
            client = ApiGatewayClient(
                http_client=http_client,
                internal_api_secret="test-internal-secret",
            )
            variant = await client.get_product_variant(variant_id)
            await client.update_product_variant(
                variant_id,
                admin=build_admin_actor(),
                stock_quantity=12,
                stock_adjustment_reason="Inventory delivery",
            )
            await client.archive_product_variant(variant_id)

        assert variant.product_id == UUID("00000000-0000-0000-0000-000000000010")
        assert variant.cost_amount == 900
        assert variant.reserved_quantity == 1

    asyncio.run(scenario())


def test_get_product_variant_by_sku_returns_none_or_variant() -> None:
    async def scenario() -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            assert request.headers[INTERNAL_SECRET_HEADER] == "test-internal-secret"
            if request.url.path.endswith("/missing"):
                return httpx.Response(404)
            return httpx.Response(
                200, json=build_admin_product_details_payload()["variants"][0]
            )

        async with httpx.AsyncClient(
            base_url="http://api.local:8000", transport=httpx.MockTransport(handler)
        ) as http_client:
            client = ApiGatewayClient(
                http_client=http_client, internal_api_secret="test-internal-secret"
            )
            assert await client.get_product_variant_by_sku("missing") is None
            variant = await client.get_product_variant_by_sku("GATSBY-HC")
            assert variant is not None
            assert variant.sku == "GATSBY-HC"

    asyncio.run(scenario())


def test_product_variant_image_requests_use_protected_api() -> None:
    async def scenario() -> None:
        variant_id = UUID("00000000-0000-0000-0000-000000000012")
        image_id = UUID("00000000-0000-0000-0000-000000000013")
        image_payload = {
            "id": str(image_id),
            "image_url": "https://images.example/catalog/new.webp",
            "sort_order": 0,
        }

        async def handler(request: httpx.Request) -> httpx.Response:
            assert request.headers[INTERNAL_SECRET_HEADER] == "test-internal-secret"
            if request.method == "POST" and request.url.path.endswith("/images"):
                assert json.loads(request.content) == {
                    "image_url": "https://images.example/catalog/new.webp",
                    "sort_order": 1,
                }
                return httpx.Response(201, json=image_payload)
            if request.method == "PATCH":
                assert request.url.path == (
                    f"/internal/admin/products/variant-images/{image_id}"
                )
                assert json.loads(request.content) == {
                    "image_url": "https://images.example/catalog/replaced.webp",
                }
                return httpx.Response(200, json=image_payload)
            if request.method == "POST" and request.url.path.endswith("/move"):
                assert json.loads(request.content) == {"position": 0}
                return httpx.Response(200, json=image_payload)
            if request.method == "DELETE":
                assert request.url.path == (
                    f"/internal/admin/products/variant-images/{image_id}"
                )
                return httpx.Response(204)
            raise AssertionError(f"Unexpected request: {request.method} {request.url}")

        async with httpx.AsyncClient(
            base_url="http://api.local:8000",
            transport=httpx.MockTransport(handler),
        ) as http_client:
            client = ApiGatewayClient(
                http_client=http_client,
                internal_api_secret="test-internal-secret",
            )
            added_image = await client.add_product_variant_image(
                variant_id,
                image_url="https://images.example/catalog/new.webp",
                sort_order=1,
            )
            await client.replace_product_variant_image(
                image_id,
                image_url="https://images.example/catalog/replaced.webp",
            )
            await client.move_product_variant_image(image_id, position=0)
            await client.delete_product_variant_image(image_id)

        assert added_image.id == image_id
        assert added_image.sort_order == 0

    asyncio.run(scenario())


def test_create_product_variant_sends_admin_and_image_urls() -> None:
    async def scenario() -> None:
        product_id = UUID("00000000-0000-0000-0000-000000000010")
        variant_id = UUID("00000000-0000-0000-0000-000000000011")

        async def handler(request: httpx.Request) -> httpx.Response:
            assert request.url.path == f"/internal/admin/products/{product_id}/variants"
            payload = json.loads(request.content)
            assert payload["admin"]["telegram_user_id"] == 123
            assert payload["currency"] == "EUR"
            assert payload["images"] == [
                {
                    "image_url": "https://images.example/catalog/variant.jpg",
                    "sort_order": 0,
                }
            ]
            return httpx.Response(
                201,
                json={
                    "variant": {
                        "id": str(variant_id),
                        "product_id": str(product_id),
                        "sku": "BOOK-HARDCOVER",
                        "title": "Hardcover",
                        "price_amount": 1999,
                        "cost_amount": 900,
                        "currency": "EUR",
                        "stock_quantity": 20,
                        "is_active": True,
                    },
                    "images": [
                        {
                            "id": "00000000-0000-0000-0000-000000000012",
                            "image_url": "https://images.example/catalog/variant.jpg",
                            "sort_order": 0,
                        }
                    ],
                },
            )

        async with httpx.AsyncClient(
            base_url="http://api.local:8000",
            transport=httpx.MockTransport(handler),
        ) as http_client:
            client = ApiGatewayClient(
                http_client=http_client,
                internal_api_secret="test-internal-secret",
            )
            variant = await client.create_product_variant(
                product_id=product_id,
                admin=build_admin_actor(),
                sku="BOOK-HARDCOVER",
                title="Hardcover",
                price_amount=1999,
                cost_amount=900,
                stock_quantity=20,
                image_urls=("https://images.example/catalog/variant.jpg",),
            )

        assert variant.id == variant_id
        assert variant.image_urls == ("https://images.example/catalog/variant.jpg",)

    asyncio.run(scenario())


def test_create_delivery_method_sends_internal_request() -> None:
    async def scenario() -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            assert request.method == "POST"
            assert request.url.path == "/internal/admin/delivery-methods"
            assert request.headers[INTERNAL_SECRET_HEADER] == "test-internal-secret"
            assert json.loads(request.content) == {
                "code": "berlin-courier",
                "kind": "courier",
                "title": "Berlin courier",
                "description": "Same-day delivery",
                "price_amount": 499,
                "currency": "EUR",
            }
            return httpx.Response(
                201,
                json={
                    "id": "00000000-0000-0000-0000-000000000050",
                    "code": "berlin-courier",
                    "kind": "courier",
                    "title": "Berlin courier",
                    "description": "Same-day delivery",
                    "price_amount": 499,
                    "currency": "EUR",
                    "sort_order": 0,
                    "is_active": True,
                },
            )

        async with httpx.AsyncClient(
            base_url="http://api.local:8000",
            transport=httpx.MockTransport(handler),
        ) as http_client:
            client = ApiGatewayClient(
                http_client=http_client,
                internal_api_secret="test-internal-secret",
            )
            method = await client.create_delivery_method(
                code="berlin-courier",
                kind="courier",
                title="Berlin courier",
                description="Same-day delivery",
                price_amount=499,
            )

        assert method.code == "berlin-courier"
        assert method.price_amount == 499

    asyncio.run(scenario())


def test_pending_review_orders_are_read_with_internal_secret() -> None:
    async def scenario() -> None:
        received_request: httpx.Request | None = None

        async def handler(request: httpx.Request) -> httpx.Response:
            nonlocal received_request
            received_request = request
            return httpx.Response(
                status_code=200,
                json={
                    "items": [
                        {
                            "id": "00000000-0000-0000-0000-000000000040",
                            "payment_method": "cash",
                            "status": "pending_review",
                            "currency": "EUR",
                            "total_amount": 262300,
                            "reservation_expires_at": "2030-01-01T12:00:00Z",
                            "created_at": "2030-01-01T12:00:00Z",
                            "items": [
                                {
                                    "product_variant_id": (
                                        "00000000-0000-0000-0000-000000000030"
                                    ),
                                    "product_title": "Pod device",
                                    "variant_title": "Mango, 20 mg",
                                    "sku": "POD-MANGO-20",
                                    "quantity": 2,
                                    "unit_price_amount": 129900,
                                    "line_total_amount": 259800,
                                    "currency": "EUR",
                                },
                            ],
                            "delivery": {
                                "method_code": "pickup-store",
                                "method_kind": "pickup",
                                "method_title": "Store pickup",
                                "price_amount": 2500,
                                "currency": "EUR",
                                "pickup_point_code": "store-1",
                            },
                        },
                    ],
                },
            )

        async with httpx.AsyncClient(
            base_url="http://api.local:8000",
            transport=httpx.MockTransport(handler),
        ) as http_client:
            client = ApiGatewayClient(
                http_client=http_client,
                internal_api_secret="test-internal-secret",
            )
            orders = await client.get_pending_review_orders()

        assert len(orders) == 1
        assert orders[0].id == UUID("00000000-0000-0000-0000-000000000040")
        assert orders[0].payment_method == "cash"
        assert orders[0].created_at == datetime(2030, 1, 1, 12, 0, tzinfo=UTC)
        assert orders[0].items[0].quantity == 2
        assert received_request is not None
        assert received_request.method == "GET"
        assert (
            str(received_request.url)
            == "http://api.local:8000/internal/admin/orders/pending-review?limit=20"
        )
        assert (
            received_request.headers[INTERNAL_SECRET_HEADER] == "test-internal-secret"
        )

    asyncio.run(scenario())


def test_accept_order_sends_admin_actor() -> None:
    async def scenario() -> None:
        received_request: httpx.Request | None = None
        order_id = UUID("00000000-0000-0000-0000-000000000040")

        async def handler(request: httpx.Request) -> httpx.Response:
            nonlocal received_request
            received_request = request
            return httpx.Response(
                status_code=200,
                json={
                    "id": str(order_id),
                    "status": "awaiting_payment",
                    "payment_method": "cash",
                    "reservation_expires_at": "2030-01-01T12:00:00Z",
                    "accepted_by_user_id": ("00000000-0000-0000-0000-000000000001"),
                    "accepted_at": "2030-01-01T12:00:00Z",
                    "canceled_by_user_id": None,
                    "canceled_at": None,
                    "cancellation_reason": None,
                    "payment": {
                        "id": "00000000-0000-0000-0000-000000000080",
                        "status": "pending",
                        "provider": "cash",
                        "amount": 262300,
                        "currency": "EUR",
                        "confirmed_by_user_id": None,
                        "succeeded_at": None,
                    },
                },
            )

        async with httpx.AsyncClient(
            base_url="http://api.local:8000",
            transport=httpx.MockTransport(handler),
        ) as http_client:
            client = ApiGatewayClient(
                http_client=http_client,
                internal_api_secret="test-internal-secret",
            )
            order = await client.accept_order(
                order_id=order_id,
                admin=build_admin_actor(),
            )

        assert order.status == "awaiting_payment"
        assert order.payment_status == "pending"
        assert received_request is not None
        assert received_request.method == "POST"
        assert (
            str(received_request.url)
            == f"http://api.local:8000/internal/admin/orders/{order_id}/accept"
        )
        assert json.loads(received_request.content) == {
            "admin": {
                "telegram_user_id": 123,
                "telegram_username": "mark_admin",
                "first_name": "Mark",
                "last_name": None,
                "language_code": "ru",
            },
        }

    asyncio.run(scenario())
