from typing import Any
import ipaddress

from fastapi import APIRouter, Body, Depends, Header, Path, Request
from redis.exceptions import RedisError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.database import get_db
from app.models.enums import Provider
from app.services.webhook_service import WebhookService
from app.utils.exceptions import RateLimitExceededError, UnauthorizedError
from app.utils.redis_client import get_redis

router = APIRouter()


def _get_request_ip(request: Request) -> str:
    forwarded_for = request.headers.get("x-forwarded-for", "")
    if forwarded_for:
        # Use the rightmost valid IP — it's the one set by the nearest trusted proxy.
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


async def _enforce_webhook_rate_limit(request: Request, tenant_id: str, provider: Provider) -> None:
    client_ip = _get_request_ip(request)
    settings = get_settings()
    client = get_redis()
    bucket_key = f"webhook-rate-limit:{provider.value}:{tenant_id}:{client_ip}"
    try:
        current = await client.incr(bucket_key)
        if current == 1:
            await client.expire(bucket_key, settings.rate_limit_window_seconds)
    except RedisError:
        # Keep webhook ingestion available if Redis is temporarily unavailable.
        return
    if current > settings.webhook_rate_limit_per_ip:
        raise RateLimitExceededError(settings.rate_limit_window_seconds)


@router.post("/{tenant_id}/{provider}")
async def handle_webhook(
    request: Request,
    tenant_id: str = Path(..., pattern=r"^[0-9a-f\-]{36}$"),
    provider: Provider = Path(...),
    payload: dict[str, Any] = Body(
        ...,
        examples=[
            {
                "event": "payment.captured",
                "payload": {
                    "payment": {
                        "entity": {
                            "id": "pay_test_123",
                            "order_id": "order_test_123",
                            "status": "captured",
                        }
                    }
                },
            }
        ],
    ),
    x_razorpay_signature: str | None = Header(default=None),
    stripe_signature: str | None = Header(default=None),
    x_paytm_checksum: str | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
):
    await _enforce_webhook_rate_limit(request, tenant_id, provider)
    signature = x_razorpay_signature or stripe_signature or x_paytm_checksum
    if not signature:
        raise UnauthorizedError("Missing provider webhook signature")
    body = await request.body()
    return await WebhookService(db).process_webhook(tenant_id, provider, body, signature)
