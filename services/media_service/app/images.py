import warnings
from dataclasses import dataclass
from io import BytesIO

from PIL import Image, ImageOps, UnidentifiedImageError


class ImageValidationError(ValueError):
    pass


@dataclass(frozen=True)
class ValidatedImage:
    content_type: str
    extension: str


@dataclass(frozen=True)
class NormalizedImage:
    content: bytes
    content_type: str = "image/webp"
    extension: str = "webp"


_FORMAT_DETAILS = {
    "JPEG": ("image/jpeg", "jpg"),
    "PNG": ("image/png", "png"),
    "WEBP": ("image/webp", "webp"),
}


def validate_image(
    content: bytes,
    declared_content_type: str,
    max_pixels: int,
) -> ValidatedImage:
    if not content:
        raise ImageValidationError("Image is empty")

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            image = Image.open(BytesIO(content))
            if image.width * image.height > max_pixels:
                raise ImageValidationError("Image has too many pixels")
            image.verify()
    except (
        OSError,
        SyntaxError,
        UnidentifiedImageError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ) as error:
        raise ImageValidationError("File is not a valid image") from error

    details = _FORMAT_DETAILS.get(image.format or "")
    if details is None:
        raise ImageValidationError("Only JPEG, PNG, and WebP images are allowed")

    content_type, extension = details
    if declared_content_type.split(";", 1)[0].strip().lower() != content_type:
        raise ImageValidationError("Image content type does not match its contents")

    return ValidatedImage(content_type=content_type, extension=extension)


def normalize_image(
    content: bytes,
    *,
    width: int,
    height: int,
    webp_quality: int,
) -> NormalizedImage:
    """Fit an image inside a uniform cover canvas without cropping its contents."""
    try:
        with Image.open(BytesIO(content)) as source:
            image = ImageOps.exif_transpose(source).convert("RGB")
            contained_image = ImageOps.contain(
                image,
                (width, height),
                method=Image.Resampling.LANCZOS,
            )
    except (OSError, SyntaxError, UnidentifiedImageError) as error:
        raise ImageValidationError("File cannot be normalized") from error

    canvas = Image.new("RGB", (width, height), "#f5f6f8")
    offset = (
        (width - contained_image.width) // 2,
        (height - contained_image.height) // 2,
    )
    canvas.paste(contained_image, offset)

    output = BytesIO()
    canvas.save(output, format="WEBP", quality=webp_quality, method=6)
    return NormalizedImage(content=output.getvalue())
