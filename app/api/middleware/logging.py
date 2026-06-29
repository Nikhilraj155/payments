import json
import re
import time
import uuid
from typing import Any

from fastapi import Request
from fastapi.responses import JSONResponse

from app.database import async_session_maker
from app.models import RequestLog
from app.config import get_settings

SENSITIVE_FIELD_PATTERNS = [
    re.compile(pattern, re.IGNORECASE)
    for pattern in [
        r"authorization",
        r"api[_-]?key",
        r"card",
        r"cvv",
        r"credentials",
        r"secret",
        r"password",
        r"signature",
        r"checksum",
        r"hmac",
        r"token",
        r"merchant_key",
    ]
]


def _is_sensitive_field(key: str) -> bool:
    return any(pattern.search(key) for pattern in SENSITIVE_FIELD_PATTERNS)


def sanitize_body(value: Any) -> Any:
    """Redact sensitive fields recursively before logging."""

    if isinstance(value, dict):
        return {
            key: "***REDACTED***" if _is_sensitive_field(key) else sanitize_body(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [sanitize_body(item) for item in value]
    return value


async def persist_request_log(
    *,
    request_id: str,
    tenant_id: str | None,
    method: str,
    path: str,
    query_params: dict,
    request_body: dict,
    response_status: int,
    duration_ms: int,
    ip_address: str | None,
    user_agent: str | None,
) -> None:
    async with async_session_maker() as db:
        db.add(
            RequestLog(
                request_id=request_id,
                tenant_id=tenant_id,
                method=method,
                path=path,
                query_params=sanitize_body(query_params),
                request_body=sanitize_body(request_body),
                response_status=response_status,
                duration_ms=duration_ms,
                ip_address=ip_address,
                user_agent=user_agent,
            )
        )
        await db.commit()


async def request_logging_middleware(request: Request, call_next):
    request_id = str(uuid.uuid4())
    request.state.request_id = request_id
    start = time.perf_counter()

    body = await request.body()
    request._body = body
    max_body_bytes = get_settings().max_request_body_bytes
    if len(body) > max_body_bytes:
        return JSONResponse(
            status_code=413,
            content={
                "error": {
                    "code": "REQUEST_TOO_LARGE",
                    "message": f"Request body exceeds {max_body_bytes} bytes",
                    "details": {},
                },
                "request_id": request_id,
            },
        )

    async def receive():
        return {"type": "http.request", "body": body, "more_body": False}

    request._receive = receive
    try:
        request_body = json.loads(body.decode("utf-8")) if body else {}
    except json.JSONDecodeError:
        request_body = {}

    response = await call_next(request)
    duration_ms = int((time.perf_counter() - start) * 1000)

    try:
        await persist_request_log(
            request_id=request_id,
            tenant_id=getattr(request.state, "tenant_id", None),
            method=request.method,
            path=request.url.path,
            query_params=dict(request.query_params),
            request_body=request_body,
            response_status=response.status_code,
            duration_ms=duration_ms,
            ip_address=request.client.host if request.client else None,
            user_agent=request.headers.get("user-agent"),
        )
    except Exception:
        # Request logging must never break payment API traffic.
        pass

    response.headers["X-Request-ID"] = request_id
    response.headers["X-Response-Time-Ms"] = str(duration_ms)
    return response
