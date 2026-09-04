import asyncio

from app.worker import (
    get_database_pool,
    get_queue_redis,
    shutdown,
    startup,
)


def test_worker_startup_connects_to_postgres_and_redis() -> None:
    async def scenario() -> None:
        context: dict[str, object] = {}
        await startup(context)

        try:
            database_pool = get_database_pool(context)
            queue_redis = get_queue_redis(context)

            async with database_pool.acquire() as connection:
                assert await connection.fetchval("SELECT 1") == 1
            assert await queue_redis.ping() is True
        finally:
            await shutdown(context)

    asyncio.run(scenario())
