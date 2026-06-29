import hashlib
import hmac
import time
import uuid
from typing import Any, Optional

import httpx

from app.config import get_settings
from app.adapters.base import (
    PaymentProviderAdapter,
    PaymentRequest,
    PaymentResponse,
    RefundRequest,
    RefundResponse,
    VerificationRequest,
)
from app.models.enums import Provider
from app.utils.exceptions import ProviderAPIError


class StripeAdapter(PaymentProviderAdapter):
    """Stripe payment provider adapter with real HTTP calls."""

    provider = Provider.STRIPE
    BASE_URL = "https://api.stripe.com/v1"

    def __init__(self, credentials: dict[str, Any]):
        super().__init__(credentials)
        self.api_key = credentials.get("secret_key") or ""
        if not self.api_key:
            raise ValueError("Stripe adapter requires non-empty 'secret_key' credential")
        self.webhook_secret = credentials.get("webhook_secret")

    async def _request(
        self,
        method: str,
        endpoint: str,
        data: Optional[dict] = None,
    ) -> dict[str, Any]:
        """Make authenticated request to Stripe API."""
        async with httpx.AsyncClient() as client:
            try:
                response = await client.request(
                    method=method,
                    url=f"{self.BASE_URL}{endpoint}",
                    data=data,
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    timeout=30.0,
                )
                response.raise_for_status()
                return response.json()
            except httpx.TimeoutException:
                raise ProviderAPIError(
                    message="Stripe API timeout",
                    provider="stripe",
                    retryable=True,
                )
            except httpx.HTTPStatusError as e:
                retryable = e.response.status_code >= 500 or e.response.status_code == 429
                raise ProviderAPIError(
                    message=f"Stripe API error: {e.response.text}",
                    provider="stripe",
                    retryable=retryable,
                )

    async def create_payment(self, request: PaymentRequest) -> PaymentResponse:
        """Create a Stripe checkout session."""
        product_name = request.metadata.get("product_name", "Payment")
        session_data = {
            "payment_method_types[]": "card",
            "mode": "payment",
            "success_url": request.return_url or "https://example.com/success",
            "cancel_url": request.return_url or "https://example.com/cancel",
            "line_items[0][price_data][currency]": request.currency.lower(),
            "line_items[0][price_data][unit_amount]": str(request.amount),
            "line_items[0][price_data][product_data][name]": product_name,
            "line_items[0][quantity]": "1",
        }

        if request.customer_email:
            session_data["customer_email"] = request.customer_email

        response = await self._request("POST", "/checkout/sessions", data=session_data)

        return PaymentResponse(
            provider_ref=response["id"],
            checkout_url=response["url"],
            status=response["payment_status"],
            raw_response=response,
        )

    async def verify_payment(self, request: VerificationRequest) -> bool:
        """Verify Stripe payment by fetching session status."""
        try:
            response = await self._request("GET", f"/checkout/sessions/{request.provider_ref}")
            return response.get("payment_status") == "paid"
        except ProviderAPIError:
            return False

    async def get_payment_status(self, provider_ref: str) -> str:
        """Get session status from Stripe."""
        response = await self._request("GET", f"/checkout/sessions/{provider_ref}")
        return response.get("payment_status", "unpaid")

    async def refund_payment(self, request: RefundRequest) -> RefundResponse:
        """Create a refund in Stripe."""
        payment_intent = request.provider_payment_ref
        if payment_intent.startswith("cs_"):
            session = await self._request("GET", f"/checkout/sessions/{payment_intent}")
            payment_intent = session.get("payment_intent")
            if not payment_intent:
                raise ProviderAPIError(
                    message="Stripe checkout session has no payment_intent to refund",
                    provider="stripe",
                    retryable=False,
                )

        refund_data = {
            "amount": request.amount,
        }
        if request.reason:
            refund_data["reason"] = request.reason

        response = await self._request(
            "POST",
            f"/refunds",
            data={"payment_intent": payment_intent, **refund_data},
        )

        return RefundResponse(
            provider_ref=response["id"],
            status=response["status"],
            raw_response=response,
        )

    async def get_refund_status(self, provider_ref: str) -> str:
        """Get refund status from Stripe."""
        response = await self._request("GET", f"/refunds/{provider_ref}")
        return response["status"]

    def verify_webhook_signature(
        self,
        payload: bytes,
        signature: str,
        webhook_secret: Optional[str] = None,
    ) -> bool:
        """Verify Stripe webhook signatures using the `t=...,v1=...` header format."""
        secret = webhook_secret or self.webhook_secret
        if not secret or not signature:
            return False

        parts = {}
        for item in signature.split(","):
            if "=" in item:
                key, value = item.split("=", 1)
                parts.setdefault(key, []).append(value)

        timestamps = parts.get("t", [])
        signatures = parts.get("v1", [])
        if not timestamps or not signatures:
            return False

        timestamp = timestamps[0]
        try:
            timestamp_int = int(timestamp)
        except ValueError:
            return False

        tolerance_seconds = get_settings().stripe_webhook_tolerance_seconds
        if abs(int(time.time()) - timestamp_int) > tolerance_seconds:
            return False

        signed_payload = timestamp.encode("utf-8") + b"." + payload
        expected = hmac.new(secret.encode("utf-8"), signed_payload, hashlib.sha256).hexdigest()
        return any(hmac.compare_digest(expected, candidate) for candidate in signatures)

    def parse_webhook_event(
        self, payload: dict[str, Any]
    ) -> tuple[str, str, str, dict[str, Any]]:
        """Parse webhook payload."""
        obj = payload.get("data", {}).get("object", {})
        event_type = payload.get("type", "checkout.session.unknown")
        event_id = payload.get("id", "")

        if event_type.startswith("checkout.session."):
            provider_payment_id = obj.get("id")
        else:
            provider_payment_id = obj.get("checkout_session") or obj.get("id") or obj.get("payment_intent")

        return (event_id, event_type, provider_payment_id, obj)
