from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

from fastapi import Depends, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from redis.exceptions import RedisError
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.database import get_db
from app.models import APIKey
from app.utils.redis_client import get_redis
from app.utils.exceptions import RateLimitExceededError, UnauthorizedError
from app.utils.security import hash_api_key

bearer_scheme = HTTPBearer(auto_error=False)


@dataclass
class AuthenticatedRequest:
    api_key_id: str
    tenant_id: Optional[str]
    is_admin: bool
    scopes: list[str]


async def authenticate(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> AuthenticatedRequest:
    if not credentials:
        raise UnauthorizedError("Missing bearer API key")

    raw_key = credentials.credentials
    result = await db.execute(select(APIKey).where(APIKey.key_hash == hash_api_key(raw_key)))
    api_key = result.scalar_one_or_none()
    now = datetime.now(timezone.utc)
    if not api_key or not api_key.is_active or api_key.revoked_at:
        raise UnauthorizedError("Invalid API key")
    if api_key.expires_at and api_key.expires_at <= now:
        raise UnauthorizedError("API key expired")

    await db.execute(update(APIKey).where(APIKey.id == api_key.id).values(last_used_at=now))
    request.state.tenant_id = api_key.tenant_id
    await db.commit()
    return AuthenticatedRequest(api_key.id, api_key.tenant_id, api_key.is_admin, api_key.scopes)


async def enforce_rate_limit(auth: AuthenticatedRequest, response: Response) -> None:
    """Redis-backed fixed-window rate limit per API key."""

    settings = get_settings()
    client = get_redis()
    now = int(datetime.now(timezone.utc).timestamp())
    window = settings.rate_limit_window_seconds
    reset_at = now + (window - (now % window))
    key = f"rate-limit:{auth.api_key_id}:{reset_at}"

    try:
        current = await client.incr(key)
        if current == 1:
            await client.expireat(key, reset_at)
    except RedisError:
        # Keep the API available if Redis is temporarily unreachable; logs/metrics can alert on this.
        return

    remaining = max(settings.rate_limit_per_key - current, 0)
    response.headers["X-RateLimit-Limit"] = str(settings.rate_limit_per_key)
    response.headers["X-RateLimit-Remaining"] = str(remaining)
    response.headers["X-RateLimit-Reset"] = str(reset_at)

    if current > settings.rate_limit_per_key:
        retry_after = max(reset_at - now, 1)
        response.headers["Retry-After"] = str(retry_after)
        raise RateLimitExceededError(retry_after)


async def rate_limited_auth(
    response: Response,
    auth: AuthenticatedRequest = Depends(authenticate),
) -> AuthenticatedRequest:
    await enforce_rate_limit(auth, response)
    return auth


def require_admin():
    async def _require_admin(auth: AuthenticatedRequest = Depends(rate_limited_auth)) -> AuthenticatedRequest:
        if not auth.is_admin:
            raise UnauthorizedError("Admin API key required")
        return auth

    return _require_admin
