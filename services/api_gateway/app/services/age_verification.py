from dataclasses import dataclass
from datetime import datetime
import re
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.age_verification import AgeVerificationEvent
from app.db.models.user import AgeStatus, User


@dataclass(frozen=True)
class AgeVerificationDecision:
    user: User
    event: AgeVerificationEvent | None
    is_idempotent_replay: bool


class AgeVerificationStatusError(ValueError):
    pass


REASON_CODE_PATTERN = re.compile(r"^[a-z0-9_]{1,64}$")


async def decide_user_age_verification(
    session: AsyncSession,
    telegram_user_id: int,
    status: AgeStatus,
    actor_user_id: UUID,
    now: datetime,
    reason_code: str | None = None,
) -> AgeVerificationDecision | None:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")

    if status is AgeStatus.PENDING:
        raise AgeVerificationStatusError("Age verification requires a decision")

    normalized_reason_code = (
        reason_code.strip().lower() if reason_code is not None else None
    )
    if status is AgeStatus.REJECTED and not normalized_reason_code:
        raise AgeVerificationStatusError(
            "Rejected age verification requires a reason code",
        )
    if (
        normalized_reason_code is not None
        and REASON_CODE_PATTERN.fullmatch(normalized_reason_code) is None
    ):
        raise AgeVerificationStatusError("Age verification reason code is invalid")

    statement = (
        select(User).where(User.telegram_user_id == telegram_user_id).with_for_update()
    )
    user = (await session.scalars(statement)).one_or_none()
    if user is None:
        return None

    if user.age_status is status:
        return AgeVerificationDecision(
            user=user,
            event=None,
            is_idempotent_replay=True,
        )

    user.age_status = status
    event = AgeVerificationEvent(
        user_id=user.id,
        actor_user_id=actor_user_id,
        status=status,
        reason_code=normalized_reason_code,
        created_at=now,
    )
    session.add(event)
    await session.flush()

    return AgeVerificationDecision(
        user=user,
        event=event,
        is_idempotent_replay=False,
    )
