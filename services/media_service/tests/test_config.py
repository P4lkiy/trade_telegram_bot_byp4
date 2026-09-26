import pytest
from pydantic import ValidationError

from app.core.config import Settings


def build_settings(**overrides: str) -> Settings:
    values = {
        "MEDIA_SERVICE_INTERNAL_API_SECRET": "a" * 32,
        "R2_BUCKET": "trade-bot-fam",
        "R2_ENDPOINT": "https://account.r2.cloudflarestorage.com",
        "R2_PUBLIC_BASE_URL": "https://public.r2.dev",
        "R2_ACCESS_KEY_ID": "access-key",
        "R2_SECRET_ACCESS_KEY": "secret-key",
    }
    values.update(overrides)
    return Settings(**values)


def test_settings_accepts_r2_configuration() -> None:
    settings = build_settings()

    assert settings.r2_bucket == "trade-bot-fam"
    assert settings.r2_public_base_url == "https://public.r2.dev"


def test_settings_rejects_short_internal_secret() -> None:
    with pytest.raises(ValidationError):
        build_settings(MEDIA_SERVICE_INTERNAL_API_SECRET="short")


def test_settings_rejects_non_https_public_url() -> None:
    with pytest.raises(ValidationError):
        build_settings(R2_PUBLIC_BASE_URL="http://localhost:9000")
