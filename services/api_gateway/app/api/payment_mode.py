from fastapi import HTTPException, status

from app.core.config import settings


def require_online_payments_enabled() -> None:
    if settings.cash_only_enabled:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
