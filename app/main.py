from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from sqlalchemy import text

from app.api.v1.router import router as v1_router
from app.api.middleware.logging import request_logging_middleware
from app.config import get_settings
from app.database import async_session_maker
from app.models.enums import Provider
from app.utils.circuit_breaker import provider_circuit_breaker
from app.utils.exceptions import PaymentServiceError
from app.utils.redis_client import get_redis

settings = get_settings()

app = FastAPI(
    title="Payment Service API",
    description="Multi-tenant payment service supporting Razorpay, Stripe, and Paytm",
    version=settings.app_version,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    openapi_tags=[
        {"name": "payments", "description": "Payment operations"},
        {"name": "refunds", "description": "Refund operations"},
        {"name": "webhooks", "description": "Webhook handlers"},
        {"name": "tenants", "description": "Tenant management"},
        {"name": "health", "description": "Health check endpoints"},
    ],
)


app.middleware("http")(request_logging_middleware)


@app.exception_handler(PaymentServiceError)
async def payment_error_handler(request: Request, exc: PaymentServiceError):
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": {"code": exc.code, "message": exc.message, "details": exc.details},
            "request_id": getattr(request.state, "request_id", None),
        },
    )


@app.get("/health", tags=["health"])
async def health():
    return {"status": "healthy", "version": settings.app_version}


@app.get("/health/live", tags=["health"])
async def live():
    return {"status": "alive"}


@app.get("/health/ready", tags=["health"])
async def ready():
    checks = {"database": False, "redis": False}
    try:
        async with async_session_maker() as db:
            await db.execute(text("SELECT 1"))
        checks["database"] = True
    except Exception:
        checks["database"] = False

    client = get_redis()
    try:
        checks["redis"] = bool(await client.ping())
    except Exception:
        checks["redis"] = False

    status = "ready" if all(checks.values()) else "not_ready"
    return JSONResponse(status_code=200 if status == "ready" else 503, content={"status": status, "checks": checks})


@app.get("/health/providers", tags=["health"])
async def provider_health():
    providers: dict[str, dict[str, bool]] = {}
    now = datetime.now(timezone.utc)
    for provider in Provider:
        state = await provider_circuit_breaker.get_state(provider.value)
        providers[provider.value] = {
            "circuit_open": bool(state.opened_until and state.opened_until > now),
        }
    return {
        "providers": providers
    }


@app.get("/tools/payment-test", include_in_schema=False)
async def payment_test_console():
    return FileResponse(Path(__file__).parent / "static" / "payment_test_console.html")


@app.post("/tools/payment-return", include_in_schema=False)
async def payment_return(request: Request):
    form = await request.form()
    query = urlencode(list(form.multi_items()))
    target = "/tools/payment-test"
    if query:
        target = f"{target}?{query}"
    return RedirectResponse(url=target, status_code=303)


app.include_router(v1_router)
