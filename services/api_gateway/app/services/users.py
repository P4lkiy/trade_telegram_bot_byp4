from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.user import User


async def upsert_telegram_user(
    session: AsyncSession,
    telegram_user_id: int,
    telegram_username: str | None,
    first_name: str | None,
    last_name: str | None,
    language_code: str | None,
) -> User:
    statement = insert(User).values(
        telegram_user_id=telegram_user_id,
        telegram_username=telegram_username,
        first_name=first_name,
        last_name=last_name,
        language_code=language_code,
    )

    statement = statement.on_conflict_do_update(
        index_elements=[User.telegram_user_id],
        set_={
            "telegram_username": telegram_username,
            "first_name": first_name,
            "last_name": last_name,
            "language_code": language_code,
            "updated_at": func.now(),
        },
    ).returning(User)

    result = await session.execute(
        statement,
        execution_options={"populate_existing": True},
    )

    return result.scalar_one()


async def get_user_by_telegram_user_id(
    session: AsyncSession,
    telegram_user_id: int,
) -> User | None:
    statement = select(User).where(
        User.telegram_user_id == telegram_user_id,
    )
    result = await session.execute(statement)

    return result.scalar_one_or_none()
