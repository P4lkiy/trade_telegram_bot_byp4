def is_admin_telegram_user_id(
    telegram_user_id: int | None,
    allowed_user_ids: frozenset[int],
) -> bool:
    return telegram_user_id is not None and telegram_user_id in allowed_user_ids
