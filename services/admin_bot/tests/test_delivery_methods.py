from app.routers.delivery_methods import (
    description_preview,
    format_delivery_draft,
    parse_price_to_minor_units,
)


def test_parse_price_to_minor_units_uses_exact_cents() -> None:
    assert parse_price_to_minor_units("4.99") == 499
    assert parse_price_to_minor_units("8,5") == 850
    assert parse_price_to_minor_units("0") == 0


def test_parse_price_to_minor_units_rejects_invalid_values() -> None:
    assert parse_price_to_minor_units("-1") is None
    assert parse_price_to_minor_units("4.999") is None
    assert parse_price_to_minor_units("1e2") is None
    assert parse_price_to_minor_units("21474836.48") is None
    assert parse_price_to_minor_units("9" * 100) is None


def test_format_delivery_draft_uses_minor_units_and_escapes_text() -> None:
    draft = {
        "code": "berlin-courier",
        "kind": "courier",
        "title": "Berlin <express>",
        "description": None,
        "price_amount": 499,
    }

    text = format_delivery_draft(draft)

    assert "4.99 EUR" in text
    assert "Berlin &lt;express&gt;" in text
    assert "не указано" in text


def test_long_description_is_shortened_only_for_telegram_message() -> None:
    original = "a" * 5_000

    preview = description_preview(original)

    assert len(preview) == 3_001
    assert original == "a" * 5_000
