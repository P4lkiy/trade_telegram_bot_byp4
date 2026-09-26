from functools import lru_cache

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: str = "dev"
    media_service_internal_api_secret: SecretStr
    media_storage_backend: str = "r2"
    media_max_image_bytes: int = Field(
        default=8 * 1024 * 1024, ge=1, le=20 * 1024 * 1024
    )
    media_max_image_pixels: int = Field(default=20_000_000, ge=1, le=100_000_000)
    media_image_width: int = Field(default=1200, ge=320, le=4096)
    media_image_height: int = Field(default=1800, ge=320, le=4096)
    media_image_webp_quality: int = Field(default=88, ge=60, le=100)
    r2_bucket: str
    r2_endpoint: str
    r2_public_base_url: str
    r2_access_key_id: SecretStr
    r2_secret_access_key: SecretStr

    model_config = SettingsConfigDict(
        env_file=(".env", "../../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @field_validator("media_service_internal_api_secret")
    @classmethod
    def validate_internal_api_secret(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value()) < 32:
            raise ValueError(
                "MEDIA_SERVICE_INTERNAL_API_SECRET must be at least 32 characters",
            )
        return value

    @field_validator("media_storage_backend")
    @classmethod
    def validate_storage_backend(cls, value: str) -> str:
        if value != "r2":
            raise ValueError("MEDIA_STORAGE_BACKEND must be r2")
        return value

    @field_validator("r2_bucket")
    @classmethod
    def validate_bucket(cls, value: str) -> str:
        if not value or len(value) > 63:
            raise ValueError("R2_BUCKET must be a valid bucket name")
        return value

    @field_validator("r2_endpoint", "r2_public_base_url")
    @classmethod
    def validate_https_url(cls, value: str) -> str:
        normalized_value = value.rstrip("/")
        if not normalized_value.startswith("https://"):
            raise ValueError("R2 URLs must use https")
        return normalized_value


@lru_cache
def get_settings() -> Settings:
    return Settings()
