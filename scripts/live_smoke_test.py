from __future__ import annotations

import asyncio
import os
import sys
import time
import uuid
from pathlib import Path

import httpx
from sqlalchemy import delete, select

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.database import async_session_maker
from app.main import app
from app.models import APIKey, Payment, Tenant


class LiveSmokeFailure(RuntimeError):
    pass


def require_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise LiveSmokeFailure(f"Missing required environment variable: {name}")
    return value


def auth_headers(token: str, *, idempotency_key: str | None = None) -> dict[str, str]:
    headers = {"Authorization": f"Bearer {token}"}
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key
    return headers


def expect(response: httpx.Response, status_code: int, label: str) -> dict:
    if response.status_code != status_code:
        try:
            body = response.json()
        except Exception:
            body = response.text
        raise LiveSmokeFailure(
            f"{label} failed: expected {status_code}, got {response.status_code}: {body}"
        )
    return response.json() if response.content else {}


async def cleanup(tenant_id: str | None, admin_key_ids: list[str]) -> None:
    async with async_session_maker() as session:
        if tenant_id:
            await session.execute(delete(Tenant).where(Tenant.id == tenant_id))
        if admin_key_ids:
            await session.execute(delete(APIKey).where(APIKey.id.in_(admin_key_ids)))
        await session.commit()


async def fetch_payment(payment_id: str) -> Payment | None:
    async with async_session_maker() as session:
        result = await session.execute(select(Payment).where(Payment.id == payment_id))
        return result.scalar_one_or_none()


async def run() -> None:
    key_id = require_env("RAZORPAY_KEY_ID")
    key_secret = require_env("RAZORPAY_KEY_SECRET")
    webhook_secret = require_env("RAZORPAY_WEBHOOK_SECRET")

    tenant_id: str | None = None

    suffix = f"{int(time.time())}-{uuid.uuid4().hex[:6]}"
    tenant_slug = f"live-smoke-{suffix}"
    idempotency_key = f"live-smoke-pay-{suffix}"

    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            print("[1/6] Health endpoints")
            expect(await client.get("/health"), 200, "GET /health")
            expect(await client.get("/health/live"), 200, "GET /health/live")
            ready = await client.get("/health/ready")
            expect(ready, 200, "GET /health/ready")

            print("[2/6] Create live smoke tenant (returns first API key)")
            tenant = expect(
                await client.post(
                    "/v1/tenants",
                    json={"name": "Live Smoke Tenant", "slug": tenant_slug},
                ),
                201,
                "POST /v1/tenants",
            )
            tenant_id = tenant["id"]
            tenant_key = tenant["api_key"]
            if not tenant_key:
                raise LiveSmokeFailure("Tenant creation did not return api_key")

            print("[3/6] Add Razorpay provider config (using tenant key)")
            expect(
                await client.post(
                    f"/v1/tenants/{tenant_id}/providers",
                    headers=auth_headers(tenant_key),
                    json={
                        "provider": "razorpay",
                        "credentials": {
                            "key_id": key_id,
                            "key_secret": key_secret,
                            "webhook_secret": webhook_secret,
                        },
                        "is_default": True,
                    },
                ),
                201,
                "POST /v1/tenants/{tenant_id}/providers",
            )

            payment_payload = {
                "amount": 100,
                "currency": "INR",
                "provider": "razorpay",
                "payment_method": "card",
                "customer": {
                    "email": "live-smoke@example.com",
                    "phone": "9876543210",
                },
                "metadata": {
                    "order_id": f"live-order-{suffix}",
                    "note": "live smoke test",
                },
                "return_url": "http://localhost:3000/payment/success",
                "webhook_url": "http://localhost:3000/webhooks/payment",
            }

            print("[4/6] Create live Razorpay payment")
            created_payment = expect(
                await client.post(
                    "/v1/payments",
                    headers=auth_headers(tenant_key, idempotency_key=idempotency_key),
                    json=payment_payload,
                ),
                201,
                "POST /v1/payments",
            )
            payment_id = created_payment["id"]

            print("[5/6] Get payment and validate provider data")
            fetched_payment = expect(
                await client.get(
                    f"/v1/payments/{payment_id}",
                    headers=auth_headers(tenant_key),
                ),
                200,
                "GET /v1/payments/{payment_id}",
            )
            payment_row = await fetch_payment(payment_id)
            if not payment_row or not payment_row.provider_ref:
                raise LiveSmokeFailure("Payment was created but provider_ref was not stored in the database")
            if not payment_row.provider_ref.startswith("order_"):
                raise LiveSmokeFailure(
                    f"Expected Razorpay order id starting with 'order_', got {payment_row.provider_ref}"
                )
            if not fetched_payment.get("checkout_url"):
                raise LiveSmokeFailure("Payment response did not include checkout_url")

            print("[6/6] Replay same payment with identical idempotency key")
            replayed_payment = expect(
                await client.post(
                    "/v1/payments",
                    headers=auth_headers(tenant_key, idempotency_key=idempotency_key),
                    json=payment_payload,
                ),
                201,
                "POST /v1/payments idempotent replay",
            )
            if replayed_payment["id"] != payment_id:
                raise LiveSmokeFailure(
                    "Idempotency replay returned a different payment id than the original request"
                )

        print(
            "\nLive smoke test passed: health checks, tenant setup, Razorpay config, "
            "tenant auth, live payment creation, payment fetch, and idempotent replay succeeded."
        )
    finally:
        if os.getenv("LIVE_SMOKE_KEEP_DATA") != "1":
            await cleanup(tenant_id, [])


if __name__ == "__main__":
    asyncio.run(run())
