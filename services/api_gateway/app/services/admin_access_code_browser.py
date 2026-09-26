from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.access_code import AccessCode
from app.db.models.user import User


@dataclass(frozen=True)
class AccessCodeRecord:
    code: AccessCode
    redeemed_by_telegram_user_id: int | None


@dataclass(frozen=True)
class AccessCodePage:
    items: tuple[AccessCodeRecord, ...]
    has_more: bool


def access_code_record_query():
    return select(AccessCode, User.telegram_user_id).outerjoin(
        User, User.id == AccessCode.redeemed_by_user_id
    )


async def list_admin_access_codes(
    session: AsyncSession, *, offset: int = 0, limit: int = 10
) -> AccessCodePage:
    statement = (
        access_code_record_query()
        .order_by(AccessCode.created_at.desc(), AccessCode.id.desc())
        .offset(offset)
        .limit(limit + 1)
    )
    rows = (await session.execute(statement)).all()
    return AccessCodePage(
        items=tuple(
            AccessCodeRecord(code=code, redeemed_by_telegram_user_id=telegram_id)
            for code, telegram_id in rows[:limit]
        ),
        has_more=len(rows) > limit,
    )


async def find_admin_access_code(
    session: AsyncSession,
    *,
    code_id: UUID | None = None,
    code_digest: str | None = None,
) -> AccessCodeRecord | None:
    if (code_id is None) == (code_digest is None):
        raise ValueError("Provide exactly one code identifier")
    statement = access_code_record_query().where(
        AccessCode.id == code_id
        if code_id is not None
        else AccessCode.code_digest == code_digest
    )
    row = (await session.execute(statement)).one_or_none()
    if row is None:
        return None
    code, telegram_id = row
    return AccessCodeRecord(code=code, redeemed_by_telegram_user_id=telegram_id)
