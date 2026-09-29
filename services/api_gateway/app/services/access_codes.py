from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.access_code import AccessCode, AccessCodeStatus
from app.db.models.user import AccessStatus, User
from app.security.access_code_crypto import (
    AccessCodeFormatError,
    calculate_access_code_digest,
    derive_access_code,
    generate_access_code,
)


@dataclass(frozen=True)
class CreatedAccessCode:
    access_code: AccessCode
    raw_code: str


@dataclass(frozen=True)
class RedeemedAccessCode:
    access_code: AccessCode
    user: User


class AccessCodeRedemptionError(ValueError):
    pass


class AccessCodeRevocationUnavailableError(ValueError):
    pass


class AccessCodeIssuanceConflictError(ValueError):
    pass


async def create_access_code_idempotent(
    session: AsyncSession,
    *,
    request_id: UUID,
    created_by_user_id: UUID,
    expires_at: datetime,
    hmac_secret: str,
) -> CreatedAccessCode:
    if expires_at.tzinfo is None or expires_at.utcoffset() is None:
        raise ValueError("expires_at must be timezone-aware")
    raw_code = derive_access_code(request_id, hmac_secret)
    code_digest = calculate_access_code_digest(raw_code, hmac_secret)
    statement = (
        insert(AccessCode)
        .values(
            id=request_id,
            code_digest=code_digest,
            created_by_user_id=created_by_user_id,
            expires_at=expires_at,
        )
        .on_conflict_do_nothing(index_elements=[AccessCode.id])
    )
    await session.execute(statement)
    code = (
        await session.scalars(
            select(AccessCode).where(AccessCode.id == request_id).with_for_update()
        )
    ).one_or_none()
    if (
        code is None
        or code.created_by_user_id != created_by_user_id
        or code.code_digest != code_digest
    ):
        raise AccessCodeIssuanceConflictError(
            "Request ID cannot be reused with this issuer or secret"
        )
    return CreatedAccessCode(access_code=code, raw_code=raw_code)


async def revoke_access_code(
    session: AsyncSession,
    *,
    code_id: UUID,
    revoked_by_user_id: UUID,
    now: datetime,
) -> AccessCode | None:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    code = (
        await session.scalars(
            select(AccessCode).where(AccessCode.id == code_id).with_for_update()
        )
    ).one_or_none()
    if code is None:
        return None
    if code.status is AccessCodeStatus.REVOKED:
        return code
    if code.status is not AccessCodeStatus.ACTIVE:
        raise AccessCodeRevocationUnavailableError("Redeemed code cannot be revoked")
    code.status = AccessCodeStatus.REVOKED
    code.revoked_at = now
    code.revoked_by_user_id = revoked_by_user_id
    await session.flush()
    return code


async def create_access_code(
    session: AsyncSession,
    created_by_user_id: UUID,
    expires_at: datetime,
    hmac_secret: str,
    assigned_to_user_id: UUID | None = None,
) -> CreatedAccessCode:
    if expires_at.tzinfo is None:
        raise ValueError("expires_at must be timezone-aware")

    if expires_at <= datetime.now(UTC):
        raise ValueError("expires_at must be in the future")

    raw_code = generate_access_code()
    code_digest = calculate_access_code_digest(
        access_code=raw_code,
        secret=hmac_secret,
    )
    access_code = AccessCode(
        code_digest=code_digest,
        created_by_user_id=created_by_user_id,
        assigned_to_user_id=assigned_to_user_id,
        expires_at=expires_at,
    )

    session.add(access_code)
    await session.flush()

    return CreatedAccessCode(
        access_code=access_code,
        raw_code=raw_code,
    )


async def redeem_access_code(
    session: AsyncSession,
    access_code: str,
    telegram_user_id: int,
    hmac_secret: str,
    now: datetime | None = None,
) -> RedeemedAccessCode:
    try:
        code_digest = calculate_access_code_digest(
            access_code=access_code,
            secret=hmac_secret,
        )
    except AccessCodeFormatError as error:
        raise AccessCodeRedemptionError(
            "Invalid or unavailable access code",
        ) from error

    current_time = datetime.now(UTC) if now is None else now

    user_result = await session.execute(
        select(User).where(User.telegram_user_id == telegram_user_id).with_for_update()
    )
    user = user_result.scalar_one_or_none()

    if user is None or user.access_status != AccessStatus.NO_ACCESS:
        raise AccessCodeRedemptionError("Invalid or unavailable access code")

    access_code_result = await session.execute(
        select(AccessCode)
        .where(AccessCode.code_digest == code_digest)
        .with_for_update()
    )
    stored_access_code = access_code_result.scalar_one_or_none()

    if stored_access_code is None:
        raise AccessCodeRedemptionError("Invalid or unavailable access code")

    if stored_access_code.status != AccessCodeStatus.ACTIVE:
        raise AccessCodeRedemptionError("Invalid or unavailable access code")

    if stored_access_code.expires_at <= current_time:
        raise AccessCodeRedemptionError("Invalid or unavailable access code")

    if (
        stored_access_code.assigned_to_user_id is not None
        and stored_access_code.assigned_to_user_id != user.id
    ):
        raise AccessCodeRedemptionError("Invalid or unavailable access code")

    stored_access_code.status = AccessCodeStatus.REDEEMED
    stored_access_code.redeemed_by_user_id = user.id
    stored_access_code.redeemed_at = current_time
    user.access_status = AccessStatus.CODE_ACTIVATED

    await session.flush()

    return RedeemedAccessCode(
        access_code=stored_access_code,
        user=user,
    )
