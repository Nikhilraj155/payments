from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import os
import sys
import time
import uuid
from pathlib import Path
from dataclasses import dataclass
from typing import Any, Callable

import httpx
from sqlalchemy import delete

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.adapters.base import (
    PaymentProviderAdapter,
    PaymentRequest,
    PaymentResponse,
    RefundRequest,
    RefundResponse,
    VerificationRequest,
)
from app.database import async_session_maker
from app.main import app
from app.models import APIKey, Tenant
from app.models.enums import Environment, Provider
from app.services import payment_orchestrator as payment_orchestrator_module
from app.services import refund_service as refund_service_module
from app.services import tenant_service as tenant_service_module
from app.services import webhook_service as webhook_service_module
from app.services.tenant_service import TenantService


class SmokeFailure(RuntimeError):
    pass


@dataclass
class SmokeContext:
    admin_key: str
    tenant_id: str | None = None
    tenant_key: str | None = None
    smoke_slug: str | None = None
    created_admin_key_ids: list[str] | None = None


class FakeProviderAdapter(PaymentProviderAdapter):
    provider = Provider.RAZORPAY

    def __init__(self, credentials: dict[str, Any]):
        super().__init__(credentials)
        self.key_secret = credentials["key_secret"]
        self.webhook_secret = credentials.get("webhook_secret", self.key_secret)

    async def create_payment(self, request: PaymentRequest) -> PaymentResponse:
        order_id = f"order_smoke_{uuid.uuid4().hex[:12]}"
        return PaymentResponse(
            provider_ref=order_id,
            checkout_url=f"https://checkout.example.test/{order_id}",
            status="created",
            raw_response={"id": order_id, "status": "created", "request": request.metadata},
        )

    async def verify_payment(self, request: VerificationRequest) -> bool:
        order_id = request.provider_data.get("provider_order_id") or request.provider_data.get(
            "razorpay_order_id"
        )
        payment_id = request.provider_data.get("provider_payment_id") or request.provider_data.get(
            "razorpay_payment_id"
        )
        signature = request.provider_data.get("signature") or request.provider_data.get(
            "razorpay_signature"
        )
        if not all([order_id, payment_id, signature]):
            return False
        message = f"{order_id}|{payment_id}".encode("utf-8")
        expected = hmac.new(self.key_secret.encode("utf-8"), message, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, signature)

    async def get_payment_status(self, provider_ref: str) -> str:
        return "captured"

    async def refund_payment(self, request: RefundRequest) -> RefundResponse:
        refund_id = f"rfnd_smoke_{uuid.uuid4().hex[:12]}"
        return RefundResponse(
            provider_ref=refund_id,
            status="processed",
            raw_response={
                "id": refund_id,
                "payment_ref": request.provider_payment_ref,
                "amount": request.amount,
            },
        )

    async def get_refund_status(self, provider_ref: str) -> str:
        return "processed"

    def verify_webhook_signature(
        self, payload: bytes, signature: str, webhook_secret: str | None = None
    ) -> bool:
        secret = webhook_secret or self.webhook_secret
        expected = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, signature)

    def parse_webhook_event(self, payload: dict[str, Any]) -> tuple[str, str, str, dict[str, Any]]:
        event_type = payload["event"]
        entity = payload["payload"]["payment"]["entity"]
        event_id = f"{event_type}:{entity['id']}"
        payment_ref = entity["order_id"]
        return event_id, event_type, payment_ref, entity


def fake_get_adapter_class(provider: Provider) -> type[PaymentProviderAdapter]:
    return FakeProviderAdapter


def patch_adapters() -> Callable[[], None]:
    originals = {
        "payment_orchestrator": payment_orchestrator_module.get_adapter_class,
        "refund_service": refund_service_module.get_adapter_class,
        "webhook_service": webhook_service_module.get_adapter_class,
    }
    payment_orchestrator_module.get_adapter_class = fake_get_adapter_class
    refund_service_module.get_adapter_class = fake_get_adapter_class
    webhook_service_module.get_adapter_class = fake_get_adapter_class

    def restore() -> None:
        payment_orchestrator_module.get_adapter_class = originals["payment_orchestrator"]
        refund_service_module.get_adapter_class = originals["refund_service"]
        webhook_service_module.get_adapter_class = originals["webhook_service"]

    return restore


async def bootstrap_admin_key() -> tuple[str, str]:
    async with async_session_maker() as session:
        service = TenantService(session)
        api_key, raw_key = await service.create_api_key(
            name=f"Smoke Admin {int(time.time())}",
            environment=Environment.TEST,
            scopes=["*"],
            is_admin=True,
        )
        return api_key.id, raw_key


async def cleanup_smoke_data(ctx: SmokeContext) -> None:
    async with async_session_maker() as session:
        if ctx.tenant_id:
            await session.execute(delete(Tenant).where(Tenant.id == ctx.tenant_id))
        if ctx.created_admin_key_ids:
            await session.execute(delete(APIKey).where(APIKey.id.in_(ctx.created_admin_key_ids)))
        await session.commit()


def expect(response, status_code: int, label: str) -> dict[str, Any]:
    if response.status_code != status_code:
        try:
            body = response.json()
        except Exception:
            body = response.text
        raise SmokeFailure(f"{label} failed: expected {status_code}, got {response.status_code}: {body}")
    if response.headers.get("content-type", "").startswith("application/json"):
        return response.json()
    return {}


def auth_headers(token: str, *, idempotency_key: str | None = None) -> dict[str, str]:
    headers = {"Authorization": f"Bearer {token}"}
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key
    return headers


def sign_webhook(secret: str, payload: dict[str, Any]) -> tuple[bytes, str]:
    body = json.dumps(payload).encode("utf-8")
    signature = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return body, signature


async def run_smoke() -> None:
    restore = patch_adapters()
    ctx = SmokeContext(admin_key="", created_admin_key_ids=[])
    provider_secret = "smoke_provider_secret"
    webhook_secret = "smoke_webhook_secret"

    try:
        admin_api_key_id, admin_key = await bootstrap_admin_key()
        ctx.admin_key = admin_key
        ctx.created_admin_key_ids.append(admin_api_key_id)

        suffix = f"{int(time.time())}-{uuid.uuid4().hex[:6]}"
        ctx.smoke_slug = f"smoke-{suffix}"

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            print("[1/9] Health endpoints")
            expect(await client.get("/health"), 200, "GET /health")
            expect(await client.get("/health/live"), 200, "GET /health/live")
            expect(await client.get("/health/providers"), 200, "GET /health/providers")
            ready = await client.get("/health/ready")
            expect(ready, 200, "GET /health/ready")

            print("[2/9] Create tenant (returns first API key)")
            tenant = expect(
                await client.post(
                    "/v1/tenants",
                    json={"name": "Smoke Tenant", "slug": ctx.smoke_slug},
                ),
                201,
                "POST /v1/tenants",
            )
            ctx.tenant_id = tenant["id"]
            ctx.tenant_key = tenant["api_key"]
            if not ctx.tenant_key:
                raise SmokeFailure("Tenant creation did not return api_key")

            print("[3/9] Add provider config (using tenant key)")
            expect(
                await client.post(
                    f"/v1/tenants/{ctx.tenant_id}/providers",
                    headers=auth_headers(ctx.tenant_key),
                    json={
                        "provider": "razorpay",
                        "credentials": {
                            "key_id": "smoke_key_id",
                            "key_secret": provider_secret,
                            "webhook_secret": webhook_secret,
                        },
                        "is_default": True,
                    },
                ),
                201,
                "POST /v1/tenants/{tenant_id}/providers",
            )

            print("[4/9] Create payment")
            payment = expect(
                await client.post(
                    "/v1/payments",
                    headers=auth_headers(ctx.tenant_key, idempotency_key="smoke-pay-001"),
                    json={
                        "amount": 10000,
                        "currency": "INR",
                        "provider": "razorpay",
                        "payment_method": "card",
                        "customer": {
                            "email": "smoke@example.com",
                            "phone": "9876543210",
                        },
                        "metadata": {"order_id": f"smoke-order-{suffix}", "note": "smoke"},
                        "return_url": "http://localhost:3000/payment/success",
                        "webhook_url": "http://localhost:3000/webhooks/payment",
                    },
                ),
                201,
                "POST /v1/payments",
            )
            payment_id = payment["id"]

            print("[5/9] Get payment")
            fetched_payment = expect(
                await client.get(
                    f"/v1/payments/{payment_id}",
                    headers=auth_headers(ctx.tenant_key),
                ),
                200,
                "GET /v1/payments/{payment_id}",
            )
            provider_ref = fetched_payment.get("provider_ref") or payment.get("provider_ref")
            if not provider_ref:
                async with async_session_maker() as session:
                    payment_record = await payment_orchestrator_module.PaymentOrchestrator(session).get_payment(
                        ctx.tenant_id or "", payment_id
                    )
                    provider_ref = payment_record.provider_ref or ""
            if not provider_ref:
                raise SmokeFailure("Payment provider_ref was missing after create/get payment")

            print("[6/9] Process webhook")
            webhook_payment_id = f"pay_smoke_{uuid.uuid4().hex[:8]}"
            webhook_payload = {
                "event": "payment.captured",
                "payload": {
                    "payment": {
                        "entity": {
                            "id": webhook_payment_id,
                            "order_id": provider_ref,
                            "status": "captured",
                        }
                    }
                },
            }
            webhook_body, webhook_signature = sign_webhook(webhook_secret, webhook_payload)
            expect(
                await client.post(
                    f"/v1/webhooks/{ctx.tenant_id}/razorpay",
                    headers={"x-razorpay-signature": webhook_signature},
                    content=webhook_body,
                ),
                200,
                "POST /v1/webhooks/{tenant_id}/{provider}",
            )

            print("[7/9] Verify payment")
            verify_signature = hmac.new(
                provider_secret.encode("utf-8"),
                f"{provider_ref}|{webhook_payment_id}".encode("utf-8"),
                hashlib.sha256,
            ).hexdigest()
            verified_payment = expect(
                await client.post(
                    f"/v1/payments/{payment_id}/verify",
                    headers=auth_headers(ctx.tenant_key),
                    json={
                        "provider_payment_id": webhook_payment_id,
                        "provider_order_id": provider_ref,
                        "signature": verify_signature,
                    },
                ),
                200,
                "POST /v1/payments/{payment_id}/verify",
            )
            if verified_payment["status"] != "COMPLETED":
                raise SmokeFailure(f"Expected verified payment status COMPLETED, got {verified_payment['status']}")

            print("[8/9] Refund payment and cancel a second pending payment")
            refunded = expect(
                await client.post(
                    f"/v1/payments/{payment_id}/refunds",
                    headers=auth_headers(ctx.tenant_key, idempotency_key="smoke-refund-001"),
                    json={"amount": 10000, "reason": "Smoke refund"},
                ),
                201,
                "POST /v1/payments/{payment_id}/refunds",
            )
            if refunded["status"] != "completed":
                raise SmokeFailure(f"Expected refund status completed, got {refunded['status']}")

            pending_payment = expect(
                await client.post(
                    "/v1/payments",
                    headers=auth_headers(ctx.tenant_key, idempotency_key="smoke-pay-002"),
                    json={
                        "amount": 5000,
                        "currency": "INR",
                        "provider": "razorpay",
                        "payment_method": "upi",
                        "customer": {
                            "email": "cancel@example.com",
                            "phone": "9999999999",
                        },
                        "metadata": {"order_id": f"smoke-order-cancel-{suffix}"},
                        "return_url": "http://localhost:3000/payment/cancel",
                        "webhook_url": "http://localhost:3000/webhooks/payment",
                    },
                ),
                201,
                "POST /v1/payments (cancel setup)",
            )
            cancelled = expect(
                await client.post(
                    f"/v1/payments/{pending_payment['id']}/cancel",
                    headers=auth_headers(ctx.tenant_key, idempotency_key="smoke-cancel-001"),
                    json={"reason": "Smoke cancel", "refund_if_paid": False},
                ),
                200,
                "POST /v1/payments/{payment_id}/cancel",
            )
            if cancelled["status"] != "CANCELLED":
                raise SmokeFailure(f"Expected cancelled payment status CANCELLED, got {cancelled['status']}")

            print("[9/9] Idempotency replay")
            replayed_payment = expect(
                await client.post(
                    "/v1/payments",
                    headers=auth_headers(ctx.tenant_key, idempotency_key="smoke-pay-001"),
                    json={
                        "amount": 10000,
                        "currency": "INR",
                        "provider": "razorpay",
                        "payment_method": "card",
                        "customer": {
                            "email": "smoke@example.com",
                            "phone": "9876543210",
                        },
                        "metadata": {"order_id": f"smoke-order-{suffix}", "note": "smoke"},
                        "return_url": "http://localhost:3000/payment/success",
                        "webhook_url": "http://localhost:3000/webhooks/payment",
                    },
                ),
                201,
                "POST /v1/payments idempotent replay",
            )
            if replayed_payment["id"] != payment_id:
                raise SmokeFailure("Idempotency replay returned a different payment id")

        print("\nSmoke test passed: health, tenant, payment, webhook, verify, refund, and cancel endpoints succeeded.")
    finally:
        restore()
        if os.getenv("SMOKE_TEST_KEEP_DATA") != "1":
            await cleanup_smoke_data(ctx)


if __name__ == "__main__":
    asyncio.run(run_smoke())
