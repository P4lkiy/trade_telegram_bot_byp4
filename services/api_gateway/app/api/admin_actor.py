from pydantic import BaseModel, ConfigDict, Field


class AdminActorRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    telegram_user_id: int = Field(gt=0)
    telegram_username: str | None = Field(default=None, max_length=64)
    first_name: str = Field(min_length=1, max_length=128)
    last_name: str | None = Field(default=None, max_length=128)
    language_code: str | None = Field(default=None, max_length=16)
