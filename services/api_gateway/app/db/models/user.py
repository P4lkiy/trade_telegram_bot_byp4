from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Enum,
    String,
    Text,
    Uuid,
    false,
    func,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class AccessStatus(StrEnum):
    NO_ACCESS = "no_access"
    CODE_ACTIVATED = "code_activated"
    BLOCKED = "blocked"


class AgeStatus(StrEnum):
    PENDING = "pending"
    VERIFIED = "verified"
    REJECTED = "rejected"


class PreferredLanguage(StrEnum):
    RU = "ru"
    UK = "uk"
    EN = "en"
    DE = "de"


def enum_values(enum_type: type[StrEnum]) -> list[str]:
    return [member.value for member in enum_type]


class User(Base):
    __tablename__ = "users"

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )
    telegram_user_id: Mapped[int] = mapped_column(
        BigInteger,
        unique=True,
        index=True,
    )
    telegram_username: Mapped[str | None] = mapped_column(String(64))
    first_name: Mapped[str | None] = mapped_column(String(128))
    last_name: Mapped[str | None] = mapped_column(String(128))
    phone: Mapped[str | None] = mapped_column(String(32))
    email: Mapped[str | None] = mapped_column(String(320))
    language_code: Mapped[str | None] = mapped_column(String(16))
    preferred_language: Mapped[PreferredLanguage] = mapped_column(
        Enum(
            PreferredLanguage,
            name="preferred_language",
            values_callable=enum_values,
        ),
        default=PreferredLanguage.RU,
        server_default=PreferredLanguage.RU.value,
    )
    order_notifications_enabled: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=true(),
    )
    admin_order_notifications_enabled: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=true(),
    )
    is_admin: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=false(),
    )
    is_moderator: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=false(),
    )
    access_status: Mapped[AccessStatus] = mapped_column(
        Enum(AccessStatus, name="access_status", values_callable=enum_values),
        default=AccessStatus.NO_ACCESS,
        server_default=AccessStatus.NO_ACCESS.value,
    )
    age_status: Mapped[AgeStatus] = mapped_column(
        Enum(AgeStatus, name="age_status", values_callable=enum_values),
        default=AgeStatus.PENDING,
        server_default=AgeStatus.PENDING.value,
    )
    blocked_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )
