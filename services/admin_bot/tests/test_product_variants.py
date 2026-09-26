from app.routers.product_variants import (
    build_variant_preview,
    parse_money_to_minor_units,
    parse_stock_quantity,
)


def test_parse_money_to_minor_units_uses_exact_decimal_values() -> None:
    assert parse_money_to_minor_units("19.99", allow_zero=False) == 1999
    assert parse_money_to_minor_units("8,50", allow_zero=True) == 850
    assert parse_money_to_minor_units("0", allow_zero=True) == 0


def test_parse_money_to_minor_units_rejects_invalid_values() -> None:
    assert parse_money_to_minor_units("0", allow_zero=False) is None
    assert parse_money_to_minor_units("19.999", allow_zero=False) is None
    assert parse_money_to_minor_units("1e3", allow_zero=False) is None
    assert parse_money_to_minor_units("-1", allow_zero=False) is None


def test_parse_stock_quantity_accepts_only_bounded_integers() -> None:
    assert parse_stock_quantity("0") == 0
    assert parse_stock_quantity("1000000") == 1_000_000
    assert parse_stock_quantity("1000001") is None
    assert parse_stock_quantity("3.5") is None


def test_variant_preview_warns_when_cost_is_higher_than_price() -> None:
    preview = build_variant_preview(
        {
            "product_title": "Book",
            "title": "Hardcover",
            "sku": "BOOK-HARDCOVER",
            "price_amount": 1999,
            "cost_amount": 2500,
            "stock_quantity": 10,
            "images": [{"file_id": "file-1"}],
        }
    )

    assert "19.99 EUR" in preview
    assert "25.00 EUR" in preview
    assert "Себестоимость выше цены" in preview
