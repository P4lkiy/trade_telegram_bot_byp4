import asyncio
from secrets import randbelow

from app.db.models.user import AccessStatus, AgeStatus
from app.db.session import async_session_factory, engine
from app.services.users import upsert_telegram_user, get_user_by_telegram_user_id


def test_upsert_telegram_user_creates_then_updates_profile() -> None:
    async def scenario() -> None:
        telegram_user_id = 9_000_000_000 + randbelow(1_000_000_000)

        try:
            async with async_session_factory() as session:
                try:
                    created = await upsert_telegram_user(
                        session=session,
                        telegram_user_id=telegram_user_id,
                        telegram_username="mark",
                        first_name="Mark",
                        last_name=None,
                        language_code="ru",
                    )
                    created_id = created.id

                    updated = await upsert_telegram_user(
                        session=session,
                        telegram_user_id=telegram_user_id,
                        telegram_username="mark_updated",
                        first_name="Updated Mark",
                        last_name="Jane",
                        language_code="en",
                    )

                    found_user = await get_user_by_telegram_user_id(
                        session=session,
                        telegram_user_id=telegram_user_id,
                    )

                    assert found_user is not None
                    assert found_user.id == created_id

                    assert updated.id == created_id
                    assert updated.telegram_username == "mark_updated"
                    assert updated.first_name == "Updated Mark"
                    assert updated.last_name == "Jane"
                    assert updated.language_code == "en"
                    assert updated.access_status is AccessStatus.NO_ACCESS
                    assert updated.age_status is AgeStatus.PENDING
                    assert updated.is_admin is False
                    assert updated.is_moderator is False
                finally:
                    await session.rollback()
        finally:
            await engine.dispose()

    asyncio.run(scenario())
