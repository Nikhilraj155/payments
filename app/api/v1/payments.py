from urllib.parse import urlencode, urlparse

from fastapi import APIRouter, Depends, Header, Path, Query, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import AuthenticatedRequest, rate_limited_auth
from app.models import Payment
from app.models.enums import PaymentListStatus, PaymentStatus
from app.schemas.payment import (
    CancelPaymentRequest,
    ListPaymentsParams,
    PaymentCreate,
    PaymentResponse,
    PaymentVerify,
)
from app.schemas.reconciliation import ListReconciliationLogsParams, ReconciliationLogResponse
from app.config import get_settings
from app.services.payment_orchestrator import PaymentOrchestrator
from app.services.reconciliation_service import ReconciliationService
from app.utils.exceptions import NotFoundError, UnauthorizedError

router = APIRouter()

_UUID_PATTERN = r"^[0-9a-f\-]{36}$"
_FAILED_CANCELLED_STATUSES = [PaymentStatus.FAILED, PaymentStatus.CANCELLED]


def _resolve_public_base_url(request: Request) -> str:
    """Return the public-facing base URL providers should POST back to.

    Prefers the PUBLIC_BASE_URL env override (e.g. when behind a CDN whose
    host differs from the origin the ASGI app sees); otherwise derives the
    origin from the incoming request so the service works on any deployment
    without configuration.
    """
    override = get_settings().public_base_url
    if override:
        return override.rstrip("/")
    forwarded_proto = request.headers.get("x-forwarded-proto")
    forwarded_host = request.headers.get("x-forwarded-host") or request.headers.get("host")
    scheme = forwarded_proto or request.url.scheme
    host = forwarded_host or request.url.netloc
    return f"{scheme}://{host}"


@router.post("", response_model=PaymentResponse, status_code=201)
async def create_payment(
    request: Request,
    payload: PaymentCreate,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    auth: AuthenticatedRequest = Depends(rate_limited_auth),
    db: AsyncSession = Depends(get_db),
):
    if not auth.tenant_id:
        raise UnauthorizedError("Tenant API key required")
    return await PaymentOrchestrator(db).create_payment(
        auth.tenant_id, payload, idempotency_key, public_base_url=_resolve_public_base_url(request)
    )


@router.get("/failed-cancelled", response_model=list[PaymentResponse])
async def list_failed_and_cancelled_payments(
    auth: AuthenticatedRequest = Depends(rate_limited_auth),
    db: AsyncSession = Depends(get_db),
):
    if not auth.tenant_id:
        raise UnauthorizedError("Tenant API key required")
    return await PaymentOrchestrator(db).list_tenant_payments(auth.tenant_id, _FAILED_CANCELLED_STATUSES)


@router.get("", response_model=list[PaymentResponse])
async def list_all_payments(
    status: PaymentListStatus | None = Query(default=None),
    from_date: str | None = Query(default=None, alias="from"),
    to_date: str | None = Query(default=None, alias="to"),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    auth: AuthenticatedRequest = Depends(rate_limited_auth),
    db: AsyncSession = Depends(get_db),
):
    if not auth.tenant_id:
        raise UnauthorizedError("Tenant API key required")
    normalized_status = None if status in {None, PaymentListStatus.ALL} else PaymentStatus(status.value)
    params = ListPaymentsParams(
        status=normalized_status,
        **({"from": from_date} if from_date is not None else {}),
        **({"to": to_date} if to_date is not None else {}),
        limit=limit,
        offset=offset,
    )
    return await PaymentOrchestrator(db).list_all_tenant_payments(
        auth.tenant_id,
        status=params.status,
        from_date=params.from_date,
        to_date=params.to_date,
        limit=params.limit,
        offset=params.offset,
    )


@router.get("/reconciliation-logs", response_model=list[ReconciliationLogResponse])
async def list_reconciliation_logs(
    status: PaymentListStatus | None = Query(default=None),
    from_date: str | None = Query(default=None, alias="from"),
    to_date: str | None = Query(default=None, alias="to"),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    auth: AuthenticatedRequest = Depends(rate_limited_auth),
    db: AsyncSession = Depends(get_db),
):
    if not auth.tenant_id:
        raise UnauthorizedError("Tenant API key required")
    normalized_status = None if status in {None, PaymentListStatus.ALL} else PaymentStatus(status.value)
    params = ListReconciliationLogsParams(
        status=normalized_status,
        **({"from": from_date} if from_date is not None else {}),
        **({"to": to_date} if to_date is not None else {}),
        limit=limit,
        offset=offset,
    )
    return await ReconciliationService(db).list_tenant_reconciliation_logs(
        auth.tenant_id,
        status=params.status,
        from_date=params.from_date,
        to_date=params.to_date,
        limit=params.limit,
        offset=params.offset,
    )


@router.get("/{payment_id}", response_model=PaymentResponse)
async def get_payment(
    payment_id: str = Path(..., pattern=_UUID_PATTERN),
    auth: AuthenticatedRequest = Depends(rate_limited_auth),
    db: AsyncSession = Depends(get_db),
):
    if not auth.tenant_id:
        raise UnauthorizedError("Tenant API key required")
    return await PaymentOrchestrator(db).get_payment(auth.tenant_id, payment_id)


@router.post("/{payment_id}/verify", response_model=PaymentResponse)
async def verify_payment(
    payment_id: str = Path(..., pattern=_UUID_PATTERN),
    payload: PaymentVerify = ...,
    auth: AuthenticatedRequest = Depends(rate_limited_auth),
    db: AsyncSession = Depends(get_db),
):
    if not auth.tenant_id:
        raise UnauthorizedError("Tenant API key required")
    return await PaymentOrchestrator(db).verify_payment(auth.tenant_id, payment_id, payload)


@router.api_route("/{payment_id}/return", methods=["GET", "POST"], include_in_schema=False)
async def payment_return(
    request: Request,
    payment_id: str = Path(..., pattern=_UUID_PATTERN),
    db: AsyncSession = Depends(get_db),
):
    """
    Absorbs the provider's redirect after checkout, verifies the payment
    (Razorpay posts razorpay_payment_id/order_id/signature here), then
    303-redirects the browser to the merchant's stored return_url.

    Unauthenticated: the payment_id + provider signature are the only trust
    anchors. Signature verification failure still redirects to the merchant's
    return_url with ?status=failed so the merchant UI can show an error.
    """
    orch = PaymentOrchestrator(db)
    payment = await db.get(Payment, payment_id)
    if payment is None:
        raise NotFoundError("Payment not found")

    form = await request.form() if request.method == "POST" else {}
    query_params = dict(request.query_params)
    provider_fields: dict[str, str] = {}
    for source in (form, query_params):
        for key, value in source.items():
            if isinstance(value, str):
                provider_fields[key] = value

    status = "failed"
    if payment.provider.value == "razorpay":
        verify_payload = PaymentVerify(
            provider_payment_id=provider_fields.get("razorpay_payment_id", ""),
            provider_order_id=provider_fields.get("razorpay_order_id")
            or provider_fields.get("razorpay_payment_link_id", ""),
            signature=provider_fields.get("razorpay_signature", ""),
            extra={
                k: v
                for k, v in provider_fields.items()
                if k.startswith("razorpay_")
            },
        )
        try:
            updated = await orch.verify_payment(payment.tenant_id, payment.id, verify_payload)
            if updated.api_verified:
                status = "success"
        except Exception:
            status = "failed"

    return_target = payment.return_url
    if not return_target:
        raise NotFoundError("Payment has no return_url configured")
    parsed = urlparse(return_target)
    sep = "&" if parsed.query else "?"
    params = urlencode({"status": status, "payment_id": payment.id})
    target = f"{return_target}{sep}{params}"
    return RedirectResponse(url=target, status_code=303)


@router.post("/{payment_id}/cancel", response_model=PaymentResponse)
async def cancel_payment(
    payment_id: str = Path(..., pattern=_UUID_PATTERN),
    payload: CancelPaymentRequest = ...,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    auth: AuthenticatedRequest = Depends(rate_limited_auth),
    db: AsyncSession = Depends(get_db),
):
    if not auth.tenant_id:
        raise UnauthorizedError("Tenant API key required")
    return await PaymentOrchestrator(db).cancel_payment(
        auth.tenant_id, payment_id, payload, idempotency_key
    )
