from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: str = "dev"
    app_name: str = "markjanebot-api"
    public_api_base_url: str = "https://api.example.com"

    customer_bot_token: str
    admin_bot_token: str

    customer_webhook_secret: str
    admin_webhook_secret: str

    customer_webhook_path_secret: str
    admin_webhook_path_secret: str

    miniapp_allowed_origin: str = "http://localhost:5173"
    miniapp_session_secret: str
    miniapp_session_ttl_seconds: int = 900

    access_code_hmac_secret: str

    database_url: str

    model_config = SettingsConfigDict(
        env_file=(".env", "../../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
