import json
from dataclasses import dataclass
from typing import Any, Literal

from redis.asyncio import Redis


TelegramBotKind = Literal["customer", "admin"]
UPDATE_DEDUPLICATION_LUA = """
if redis.call('EXISTS', KEYS[1]) == 1 then
    return 0
end
redis.call('XADD', KEYS[2], '*', 'payload', ARGV[1])
redis.call('SET', KEYS[1], '1', 'EX', ARGV[2])
return 1
"""


class TelegramUpdateError(ValueError):
    pass


@dataclass(frozen=True)
class TelegramUpdatePublisher:
    redis: Redis
    deduplication_ttl_seconds: int

    async def publish(
        self,
        *,
        bot_kind: TelegramBotKind,
        payload: dict[str, Any],
    ) -> bool:
        update_id = extract_update_id(payload)
        payload_json = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
        deduplication_key = f"telegram-updates:dedup:{bot_kind}:{update_id}"
        stream_key = f"telegram-updates:{bot_kind}"
        result = await self.redis.eval(
            UPDATE_DEDUPLICATION_LUA,
            2,
            deduplication_key,
            stream_key,
            payload_json,
            self.deduplication_ttl_seconds,
        )
        return bool(result)


def extract_update_id(payload: dict[str, Any]) -> int:
    update_id = payload.get("update_id")
    if isinstance(update_id, bool) or not isinstance(update_id, int) or update_id < 0:
        raise TelegramUpdateError("Telegram update_id is invalid")

    return update_id
