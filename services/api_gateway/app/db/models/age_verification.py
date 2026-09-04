from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    String,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.models.user import AgeStatus, enum_values


class AgeVerificationEvent(Base):
    __tablename__ = "age_verification_events"
    __table_args__ = (
        CheckConstraint(
            "status <> 'pending'",
            name="age_verification_event_status_is_decision",
        ),
        CheckConstraint(
            "reason_code IS NULL OR length(reason_code) > 0",
            name="age_verification_event_reason_code_not_empty",
        ),
        CheckConstraint(
            "status <> 'rejected' OR reason_code IS NOT NULL",
            name="age_verification_event_rejection_requires_reason_code",
        ),
        Index(
            "age_verification_event_user_created_at_index",
            "user_id",
            "created_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        index=True,
    )
    actor_user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        index=True,
    )
    status: Mapped[AgeStatus] = mapped_column(
        Enum(
            AgeStatus,
            name="age_status",
            values_callable=enum_values,
        ),
    )
    reason_code: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
