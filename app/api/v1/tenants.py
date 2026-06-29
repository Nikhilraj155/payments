import ipaddress

from fastapi import APIRouter, Depends, Path, Query, Request
from redis.exceptions import RedisError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.database import get_db
from app.dependencies import AuthenticatedRequest, authenticate
from app.models.enums import Environment, PaymentListStatus, PaymentStatus
from app.schemas.payment import ListPaymentsParams, PaymentResponse
from app.schemas.reconciliation import ListReconciliationLogsParams, ReconciliationLogResponse
from app.schemas.tenant import (
    APIKeyCreate,
    APIKeyCreatedResponse,
    ConfigureProviderRequest,
    TenantCreate,
    TenantCreatedResponse,
    TenantProviderPublicInfo,
    TenantPublicInfoResponse,
)
from app.services.payment_orchestrator import PaymentOrchestrator
from app.services.reconciliation_service import ReconciliationService
from app.services.tenant_service import TenantService
from app.utils.exceptions import RateLimitExceededError, UnauthorizedError
from app.utils.redis_client import get_redis

router = APIRouter()


def _get_request_ip(request: Request) -> str:
    forwarded_for = request.headers.get("x-forwarded-for", "")
    if forwarded_for:
        for candidate in reversed(forwarded_for.split(",")):
            value = candidate.strip()
            if not value:
                continue
            try:
                ipaddress.ip_address(value)
                return value
            except ValueError:
                continue
    return request.client.host if request.client else "unknown"


async def _enforce_tenant_create_rate_limit(request: Request) -> None:
    settings = get_settings()
    client_ip = _get_request_ip(request)
    client = get_redis()
    bucket_key = f"tenant-create-rate-limit:{client_ip}"
    try:
        current = await client.incr(bucket_key)
        if current == 1:
            await client.expire(bucket_key, settings.rate_limit_window_seconds)
    except RedisError:
        return
    if current > settings.tenant_create_rate_limit_per_ip:
        raise RateLimitExceededError(settings.rate_limit_window_seconds)


@router.post("", response_model=TenantCreatedResponse, status_code=201)
async def create_tenant(
    payload: TenantCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    await _enforce_tenant_create_rate_limit(request)
    service = TenantService(db)
    tenant = await service.create_tenant(payload)
    api_key, raw_key = await service.create_api_key(
        name="Default Key",
        environment=Environment.TEST,
        scopes=["payments:write", "payments:read", "refunds:write", "refunds:read"],
        tenant_id=tenant.id,
        tenant_slug=tenant.slug,
    )
    return TenantCreatedResponse(
        id=tenant.id,
        name=tenant.name,
        slug=tenant.slug,
        is_active=tenant.is_active,
        created_at=tenant.created_at,
        updated_at=tenant.updated_at,
        api_key=raw_key,
        api_key_id=api_key.id,
        api_key_prefix=api_key.key_prefix,
    )


def _require_tenant_owner(auth: AuthenticatedRequest, tenant_id: str) -> None:
    if auth.is_admin:
        return
    if auth.tenant_id != tenant_id:
        raise UnauthorizedError("Cannot manage another tenant's resources")


_UUID_PATTERN = r"^[0-9a-f\-]{36}$"


@router.post("/{tenant_id}/providers", status_code=201)
async def add_provider_config(
    tenant_id: str = Path(..., pattern=_UUID_PATTERN),
    payload: ConfigureProviderRequest = ...,
    auth: AuthenticatedRequest = Depends(authenticate),
    db: AsyncSession = Depends(get_db),
):
    _require_tenant_owner(auth, tenant_id)
    config = await TenantService(db).add_provider_config(tenant_id, payload)
    base_url = get_settings().webhook_base_url.rstrip("/")
    return {
        "id": config.id,
        "provider": config.provider,
        "is_default": config.is_default,
        "webhook_url": f"{base_url}/v1/webhooks/{tenant_id}/{config.provider}",
    }


@router.get("/{tenant_id}/public-info", response_model=TenantPublicInfoResponse)
async def get_tenant_public_info(
    request: Request,
    tenant_id: str = Path(..., pattern=_UUID_PATTERN),
    db: AsyncSession = Depends(get_db),
):
    service = TenantService(db)
    tenant = await service.get_tenant(tenant_id)
    configs = await service.list_provider_configs(tenant_id)
    base_url = str(request.base_url).rstrip("/")
    return TenantPublicInfoResponse(
        tenant_id=tenant.id,
        org_id=tenant.id,
        name=tenant.name,
        slug=tenant.slug,
        is_active=tenant.is_active,
        provider_webhook_base_url=f"{base_url}/v1/webhooks/{tenant.id}",
        providers=[
            TenantProviderPublicInfo(
                provider=config.provider,
                is_active=config.is_active,
                is_default=config.is_default,
                webhook_url=f"{base_url}/v1/webhooks/{tenant.id}/{config.provider.value}",
            )
            for config in configs
        ],
    )


@router.post("/{tenant_id}/api-keys", response_model=APIKeyCreatedResponse, status_code=201)
async def create_tenant_api_key(
    tenant_id: str = Path(..., pattern=_UUID_PATTERN),
    payload: APIKeyCreate = ...,
    auth: AuthenticatedRequest = Depends(authenticate),
    db: AsyncSession = Depends(get_db),
):
    _require_tenant_owner(auth, tenant_id)
    service = TenantService(db)
    tenant = await service.get_tenant(tenant_id)
    api_key, raw_key = await service.create_api_key(
        name=payload.name,
        environment=payload.environment,
        scopes=payload.scopes,
        tenant_id=tenant.id,
        tenant_slug=tenant.slug,
        expires_at=payload.expires_at,
    )
    return APIKeyCreatedResponse(
        id=api_key.id,
        key_prefix=api_key.key_prefix,
        name=api_key.name,
        environment=api_key.environment,
        scopes=api_key.scopes,
        is_active=api_key.is_active,
        last_used_at=api_key.last_used_at,
        expires_at=api_key.expires_at,
        created_at=api_key.created_at,
        key=raw_key,
    )


@router.get("/{tenant_id}/payments", response_model=list[PaymentResponse])
async def list_tenant_payments_by_id(
    tenant_id: str = Path(..., pattern=_UUID_PATTERN),
    status: PaymentListStatus | None = Query(default=None),
    from_date: str | None = Query(default=None, alias="from"),
    to_date: str | None = Query(default=None, alias="to"),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    tenant = await TenantService(db).get_tenant(tenant_id)
    normalized_status = None if status in {None, PaymentListStatus.ALL} else PaymentStatus(status.value)
    params = ListPaymentsParams(
        status=normalized_status,
        **({"from": from_date} if from_date is not None else {}),
        **({"to": to_date} if to_date is not None else {}),
        limit=limit,
        offset=offset,
    )
    return await PaymentOrchestrator(db).list_all_tenant_payments(
        tenant.id,
        status=params.status,
        from_date=params.from_date,
        to_date=params.to_date,
        limit=params.limit,
        offset=params.offset,
    )


@router.get("/{tenant_id}/reconciliation-logs", response_model=list[ReconciliationLogResponse])
async def list_tenant_reconciliation_logs_by_id(
    tenant_id: str = Path(..., pattern=_UUID_PATTERN),
    status: PaymentListStatus | None = Query(default=None),
    from_date: str | None = Query(default=None, alias="from"),
    to_date: str | None = Query(default=None, alias="to"),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    tenant = await TenantService(db).get_tenant(tenant_id)
    normalized_status = None if status in {None, PaymentListStatus.ALL} else PaymentStatus(status.value)
    params = ListReconciliationLogsParams(
        status=normalized_status,
        **({"from": from_date} if from_date is not None else {}),
        **({"to": to_date} if to_date is not None else {}),
        limit=limit,
        offset=offset,
    )
    return await ReconciliationService(db).list_tenant_reconciliation_logs(
        tenant.id,
        status=params.status,
        from_date=params.from_date,
        to_date=params.to_date,
        limit=params.limit,
        offset=params.offset,
    )
