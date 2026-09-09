import asyncio
from secrets import randbelow

from app.db.models.user import AccessStatus, AgeStatus, PreferredLanguage
from app.db.session import async_session_factory, engine
from app.services.users import (
    get_user_by_telegram_user_id,
    set_user_order_notifications_enabled,
    set_user_preferred_language,
    upsert_telegram_user,
)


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
                    assert updated.preferred_language is PreferredLanguage.RU
                    assert updated.order_notifications_enabled is True
                    assert updated.access_status is AccessStatus.NO_ACCESS
                    assert updated.age_status is AgeStatus.PENDING
                    assert updated.is_admin is False
                    assert updated.is_moderator is False

                    language_updated = await set_user_preferred_language(
                        session=session,
                        telegram_user_id=telegram_user_id,
                        preferred_language=PreferredLanguage.DE,
                    )

                    assert language_updated is not None
                    assert language_updated.preferred_language is PreferredLanguage.DE

                    notifications_updated = await set_user_order_notifications_enabled(
                        session=session,
                        telegram_user_id=telegram_user_id,
                        enabled=False,
                    )

                    assert notifications_updated is not None
                    assert notifications_updated.order_notifications_enabled is False

                    refreshed = await upsert_telegram_user(
                        session=session,
                        telegram_user_id=telegram_user_id,
                        telegram_username="mark_updated",
                        first_name="Updated Mark",
                        last_name="Jane",
                        language_code="uk",
                    )
                    assert refreshed.preferred_language is PreferredLanguage.DE
                    assert refreshed.order_notifications_enabled is False
                finally:
                    await session.rollback()
        finally:
            await engine.dispose()

    asyncio.run(scenario())
