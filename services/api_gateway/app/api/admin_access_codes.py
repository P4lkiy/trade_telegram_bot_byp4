from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import require_admin_bot_internal_auth
from app.api.admin_actor import AdminActorRequest
from app.core.config import settings
from app.db.models.access_code import AccessCodeStatus
from app.db.session import get_db_session
from app.security.access_code_crypto import (
    AccessCodeFormatError,
    calculate_access_code_digest,
)
from app.services.admin_access_code_browser import (
    AccessCodeRecord,
    find_admin_access_code,
    list_admin_access_codes,
)
from app.services.access_codes import (
    AccessCodeIssuanceConflictError,
    AccessCodeRevocationUnavailableError,
    create_access_code_idempotent,
    revoke_access_code,
)
from app.services.users import upsert_telegram_user

router = APIRouter(
    prefix="/internal/admin/access-codes",
    tags=["internal-admin-access-codes"],
    dependencies=[Depends(require_admin_bot_internal_auth)],
)


class CreateAccessCodeRequest(BaseModel):
    admin: AdminActorRequest
    request_id: UUID
    expires_in_days: int = Field(default=7, ge=1, le=30)


class CreateAccessCodeResponse(BaseModel):
    id: UUID
    access_code: str
    status: AccessCodeStatus
    expires_at: datetime


class AccessCodeRecordResponse(BaseModel):
    id: UUID
    status: AccessCodeStatus
    created_at: datetime
    expires_at: datetime
    redeemed_at: datetime | None
    revoked_at: datetime | None
    redeemed_by_telegram_user_id: int | None


class AccessCodeHistoryResponse(BaseModel):
    items: list[AccessCodeRecordResponse]
    has_more: bool


class FindAccessCodeRequest(BaseModel):
    query: str = Field(min_length=1, max_length=64)


class RevokeAccessCodeRequest(BaseModel):
    admin: AdminActorRequest


def build_record_response(record: AccessCodeRecord) -> AccessCodeRecordResponse:
    return AccessCodeRecordResponse(
        id=record.code.id,
        status=record.code.status,
        created_at=record.code.created_at,
        expires_at=record.code.expires_at,
        redeemed_at=record.code.redeemed_at,
        revoked_at=record.code.revoked_at,
        redeemed_by_telegram_user_id=record.redeemed_by_telegram_user_id,
    )


@router.get("", response_model=AccessCodeHistoryResponse)
async def read_access_code_history(
    response: Response,
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
    offset: Annotated[int, Query(ge=0, le=100000)] = 0,
    limit: Annotated[int, Query(ge=1, le=20)] = 10,
) -> AccessCodeHistoryResponse:
    response.headers["Cache-Control"] = "no-store"
    try:
        page = await list_admin_access_codes(db_session, offset=offset, limit=limit)
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=503, detail="Service temporarily unavailable"
        ) from error
    return AccessCodeHistoryResponse(
        items=[build_record_response(record) for record in page.items],
        has_more=page.has_more,
    )


@router.post("/lookup", response_model=AccessCodeRecordResponse)
async def lookup_access_code(
    payload: FindAccessCodeRequest,
    response: Response,
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> AccessCodeRecordResponse:
    response.headers["Cache-Control"] = "no-store"
    query = payload.query.strip()
    try:
        code_id = UUID(query)
        digest = None
    except ValueError:
        code_id = None
        try:
            digest = calculate_access_code_digest(
                access_code=query, secret=settings.access_code_hmac_secret
            )
        except AccessCodeFormatError:
            raise HTTPException(status_code=404, detail="Code not found") from None

    try:
        record = await find_admin_access_code(
            db_session, code_id=code_id, code_digest=digest
        )
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=503, detail="Service temporarily unavailable"
        ) from error
    if record is None:
        raise HTTPException(status_code=404, detail="Code not found")
    return build_record_response(record)


@router.post(
    "",
    response_model=CreateAccessCodeResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_admin_access_code(
    payload: CreateAccessCodeRequest,
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> CreateAccessCodeResponse:
    expires_at = datetime.now(UTC) + timedelta(days=payload.expires_in_days)

    try:
        admin = await upsert_telegram_user(
            session=db_session,
            telegram_user_id=payload.admin.telegram_user_id,
            telegram_username=payload.admin.telegram_username,
            first_name=payload.admin.first_name,
            last_name=payload.admin.last_name,
            language_code=payload.admin.language_code,
        )
        created = await create_access_code_idempotent(
            session=db_session,
            request_id=payload.request_id,
            created_by_user_id=admin.id,
            expires_at=expires_at,
            hmac_secret=settings.access_code_hmac_secret,
        )
        await db_session.commit()
    except AccessCodeIssuanceConflictError as error:
        await db_session.rollback()
        raise HTTPException(status_code=409, detail=str(error)) from error
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    return CreateAccessCodeResponse(
        id=created.access_code.id,
        access_code=created.raw_code,
        status=created.access_code.status,
        expires_at=created.access_code.expires_at,
    )


@router.post("/{code_id}/revoke", response_model=AccessCodeRecordResponse)
async def revoke_admin_access_code(
    code_id: UUID,
    payload: RevokeAccessCodeRequest,
    response: Response,
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> AccessCodeRecordResponse:
    response.headers["Cache-Control"] = "no-store"
    try:
        admin = await upsert_telegram_user(
            session=db_session,
            telegram_user_id=payload.admin.telegram_user_id,
            telegram_username=payload.admin.telegram_username,
            first_name=payload.admin.first_name,
            last_name=payload.admin.last_name,
            language_code=payload.admin.language_code,
        )
        code = await revoke_access_code(
            db_session,
            code_id=code_id,
            revoked_by_user_id=admin.id,
            now=datetime.now(UTC),
        )
        if code is None:
            await db_session.rollback()
            raise HTTPException(status_code=404, detail="Code not found")
        await db_session.commit()
    except AccessCodeRevocationUnavailableError as error:
        await db_session.rollback()
        raise HTTPException(status_code=409, detail="Code already redeemed") from error
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=503, detail="Service temporarily unavailable"
        ) from error

    return build_record_response(
        AccessCodeRecord(code=code, redeemed_by_telegram_user_id=None)
    )
