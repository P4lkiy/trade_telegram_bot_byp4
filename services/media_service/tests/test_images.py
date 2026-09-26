from io import BytesIO

import pytest
from PIL import Image

from app.images import ImageValidationError, normalize_image, validate_image


def build_png() -> bytes:
    image_buffer = BytesIO()
    Image.new("RGB", (1, 1), "white").save(image_buffer, format="PNG")
    return image_buffer.getvalue()


VALID_PNG = build_png()


def test_validate_image_accepts_matching_png() -> None:
    image = validate_image(VALID_PNG, "image/png", max_pixels=10)

    assert image.content_type == "image/png"
    assert image.extension == "png"


def test_validate_image_rejects_mismatched_content_type() -> None:
    with pytest.raises(ImageValidationError, match="does not match"):
        validate_image(VALID_PNG, "image/jpeg", max_pixels=10)


def test_validate_image_rejects_non_image_bytes() -> None:
    with pytest.raises(ImageValidationError, match="valid image"):
        validate_image(b"not an image", "image/png", max_pixels=10)


def test_validate_image_rejects_pillow_decompression_warning(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source_buffer = BytesIO()
    Image.new("RGB", (3, 2), "white").save(source_buffer, format="PNG")
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 4)

    with pytest.raises(ImageValidationError, match="valid image"):
        validate_image(source_buffer.getvalue(), "image/png", max_pixels=100)


def test_normalize_image_creates_uniform_webp_cover() -> None:
    source_buffer = BytesIO()
    Image.new("RGB", (200, 100), "navy").save(source_buffer, format="JPEG")

    normalized = normalize_image(
        source_buffer.getvalue(),
        width=1200,
        height=1800,
        webp_quality=88,
    )

    with Image.open(BytesIO(normalized.content)) as image:
        assert image.format == "WEBP"
        assert image.size == (1200, 1800)
        background_pixel = image.getpixel((0, 0))
        assert all(
            abs(actual - expected) <= 1
            for actual, expected in zip(background_pixel, (245, 246, 248), strict=True)
        )

    assert normalized.content_type == "image/webp"
    assert normalized.extension == "webp"
