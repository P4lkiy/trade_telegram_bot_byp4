import json
import logging
import os
import socket
from typing import Any

from aiogram import Bot, Dispatcher
from aiogram.types import Update
from pydantic import ValidationError
from redis.asyncio import Redis
from redis.exceptions import ResponseError

logger = logging.getLogger(__name__)
CONSUMER_GROUP_PREFIX = "telegram-update-consumers"
RECOVERY_IDLE_MILLISECONDS = 60_000


class TelegramUpdateConsumer:
    def __init__(
        self,
        *,
        redis_url: str,
        bot_kind: str,
        bot: Bot,
        dispatcher: Dispatcher,
    ) -> None:
        self.bot = bot
        self.bot_kind = bot_kind
        self.dispatcher = dispatcher
        self.redis_url = redis_url
        self.stream_key = f"telegram-updates:{bot_kind}"
        self.consumer_group = f"{CONSUMER_GROUP_PREFIX}:{bot_kind}"
        self.consumer_name = f"{bot_kind}-bot-{socket.gethostname()}-{os.getpid()}"

    async def run(self) -> None:
        redis = Redis.from_url(
            self.redis_url,
            encoding="utf-8",
            decode_responses=True,
        )
        try:
            await self._create_consumer_group(redis)
            while True:
                await self._recover_pending_updates(redis)
                responses = await redis.xreadgroup(
                    self.consumer_group,
                    self.consumer_name,
                    {self.stream_key: ">"},
                    count=10,
                    block=1000,
                )
                for _, entries in responses:
                    await self._process_entries(redis, entries)
        finally:
            await redis.aclose()

    async def _create_consumer_group(self, redis: Redis) -> None:
        try:
            await redis.xgroup_create(
                self.stream_key,
                self.consumer_group,
                id="0-0",
                mkstream=True,
            )
        except ResponseError as error:
            if "BUSYGROUP" not in str(error):
                raise

    async def _recover_pending_updates(self, redis: Redis) -> None:
        _, entries, _ = await redis.xautoclaim(
            self.stream_key,
            self.consumer_group,
            self.consumer_name,
            min_idle_time=RECOVERY_IDLE_MILLISECONDS,
            count=10,
        )
        await self._process_entries(redis, entries)

    async def _process_entries(
        self,
        redis: Redis,
        entries: list[tuple[str, dict[str, str]]],
    ) -> None:
        for message_id, fields in entries:
            try:
                payload = parse_update_payload(fields)
                await self.dispatcher.feed_update(
                    self.bot,
                    Update.model_validate(payload),
                )
            except (KeyError, TypeError, json.JSONDecodeError, ValidationError):
                logger.exception(
                    "Discarding malformed Telegram update", extra={"id": message_id}
                )
                await redis.xack(self.stream_key, self.consumer_group, message_id)
            except Exception:
                logger.exception(
                    "Telegram update processing failed", extra={"id": message_id}
                )
            else:
                await redis.xack(self.stream_key, self.consumer_group, message_id)


def parse_update_payload(fields: dict[str, str]) -> dict[str, Any]:
    payload = json.loads(fields["payload"])
    if not isinstance(payload, dict):
        raise TypeError("Telegram update payload must be an object")

    return payload
