from fastapi import APIRouter, Depends, Header, Path
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import AuthenticatedRequest, rate_limited_auth
from app.schemas.refund import RefundCreate, RefundResponse
from app.services.refund_service import RefundService
from app.utils.exceptions import UnauthorizedError

router = APIRouter()

_UUID_PATTERN = r"^[0-9a-f\-]{36}$"


@router.post("/{payment_id}/refunds", response_model=RefundResponse, status_code=201)
async def create_refund(
    payment_id: str = Path(..., pattern=_UUID_PATTERN),
    payload: RefundCreate = ...,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    auth: AuthenticatedRequest = Depends(rate_limited_auth),
    db: AsyncSession = Depends(get_db),
):
    if not auth.tenant_id:
        raise UnauthorizedError("Tenant API key required")
    return await RefundService(db).create_refund(auth.tenant_id, payment_id, payload, idempotency_key)
