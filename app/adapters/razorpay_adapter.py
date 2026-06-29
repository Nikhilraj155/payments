import hashlib
import hmac
import uuid
from typing import Any, Optional

import httpx

from app.adapters.base import (
    PaymentProviderAdapter,
    PaymentRequest,
    PaymentResponse,
    RefundRequest,
    RefundResponse,
    VerificationRequest,
)
from app.config import get_settings
from app.models.enums import Provider
from app.utils.exceptions import ProviderAPIError


class RazorpayAdapter(PaymentProviderAdapter):
    """Razorpay payment provider adapter with real HTTP calls."""

    provider = Provider.RAZORPAY
    BASE_URL = "https://api.razorpay.com/v1"

    def __init__(self, credentials: dict[str, Any]):
        super().__init__(credentials)
        self.key_id = credentials.get("key_id") or ""
        self.key_secret = credentials.get("key_secret") or ""
        if not self.key_id or not self.key_secret:
            raise ValueError("Razorpay adapter requires non-empty 'key_id' and 'key_secret' credentials")
        self.webhook_secret = credentials.get("webhook_secret")

    def _get_auth(self) -> tuple[str, str]:
        """Get HTTP Basic Auth credentials."""
        return (self.key_id, self.key_secret)

    async def _request(
        self,
        method: str,
        endpoint: str,
        json: Optional[dict] = None,
    ) -> dict[str, Any]:
        """Make authenticated request to Razorpay API."""
        async with httpx.AsyncClient() as client:
            try:
                response = await client.request(
                    method=method,
                    url=f"{self.BASE_URL}{endpoint}",
                    json=json,
                    auth=self._get_auth(),
                    timeout=30.0,
                )
                response.raise_for_status()
                return response.json()
            except httpx.TimeoutException:
                raise ProviderAPIError(
                    message="Razorpay API timeout",
                    provider="razorpay",
                    retryable=True,
                )
            except httpx.HTTPStatusError as e:
                retryable = e.response.status_code >= 500 or e.response.status_code == 429
                raise ProviderAPIError(
                    message=f"Razorpay API error: {e.response.text}",
                    provider="razorpay",
                    retryable=retryable,
                )

    async def create_payment(self, request: PaymentRequest) -> PaymentResponse:
        """Create a Razorpay Payment Link.

        Payment Links are standalone, auto-capturing, and reliably emit
        payment_link.paid + payment.captured webhooks — unlike the embedded
        order checkout URL, which leaves payments in created/authorized state.
        """
        our_callback_url: Optional[str] = None
        if request.payment_id:
            base = (request.public_base_url or get_settings().public_base_url or "").rstrip("/")
            if base:
                our_callback_url = f"{base}/v1/payments/{request.payment_id}/return"

        link_payload: dict[str, Any] = {
            "amount": request.amount,
            "currency": request.currency,
            "accept_partial": False,
            "description": request.metadata.get("description")
            or request.metadata.get("note")
            or f"Payment {request.payment_id or ''}".strip(),
            "customer": {
                "email": request.customer_email or "",
                "contact": request.customer_phone or "",
            },
            "notify": {"sms": False, "email": False},
            "reminder_enable": False,
            "notes": {k: str(v) for k, v in (request.metadata or {}).items()},
        }
        if our_callback_url:
            link_payload["callback_url"] = our_callback_url
            link_payload["callback_method"] = "get"
        if request.payment_id:
            link_payload["reference_id"] = request.payment_id

        response = await self._request("POST", "/payment_links", json=link_payload)

        checkout_url = response.get("short_url") or ""
        checkout_data = {
            "provider": "razorpay",
            "key": self.key_id,
            "payment_link_id": response["id"],
            "short_url": checkout_url,
            "amount": response.get("amount", request.amount),
            "currency": response.get("currency", request.currency),
            "name": request.metadata.get("merchant_name", "Payment Service"),
            "description": link_payload["description"],
            "prefill": {
                "email": request.customer_email,
                "contact": request.customer_phone,
            },
            "notes": request.metadata,
        }
        if our_callback_url:
            checkout_data["callback_url"] = our_callback_url
            checkout_data["redirect"] = True

        return PaymentResponse(
            provider_ref=response["id"],
            checkout_url=checkout_url,
            status=response.get("status", "created"),
            raw_response={**response, "checkout_data": checkout_data},
        )

    async def verify_payment(self, request: VerificationRequest) -> bool:
        """Verify Razorpay redirect signature.

        Supports both schemes:
        - Payment Link: sha256(payment_link_id|payment_link_reference_id|payment_link_status|payment_id)
        - Order checkout (legacy in-flight): sha256(order_id|payment_id)
        """
        data = request.provider_data
        signature = data.get("razorpay_signature")
        if not signature:
            return False

        link_id = data.get("razorpay_payment_link_id")
        if link_id:
            payment_id = data.get("razorpay_payment_id", "")
            ref_id = data.get("razorpay_payment_link_reference_id", "")
            status = data.get("razorpay_payment_link_status", "")
            message = f"{link_id}|{ref_id}|{status}|{payment_id}"
        else:
            order_id = data.get("razorpay_order_id")
            payment_id = data.get("razorpay_payment_id")
            if not (order_id and payment_id):
                return False
            message = f"{order_id}|{payment_id}"

        expected = hmac.new(
            self.key_secret.encode("utf-8"),
            message.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        return hmac.compare_digest(expected, signature)

    async def get_payment_status(self, provider_ref: str) -> str:
        """Get current status from Razorpay (payment link, order, or payment)."""
        if provider_ref.startswith("plink_"):
            response = await self._request("GET", f"/payment_links/{provider_ref}")
        elif provider_ref.startswith("order_"):
            response = await self._request("GET", f"/orders/{provider_ref}")
        else:
            response = await self._request("GET", f"/payments/{provider_ref}")
        return response["status"]

    async def refund_payment(self, request: RefundRequest) -> RefundResponse:
        """Create a refund in Razorpay.

        `provider_payment_ref` may be a payment link id (`plink_xxx`),
        an order id (`order_xxx`, legacy), or a direct payment id (`pay_xxx`).
        """
        payment_ref = request.provider_payment_ref
        if payment_ref.startswith("plink_"):
            link = await self._request("GET", f"/payment_links/{payment_ref}")
            payments = link.get("payments") or []
            captured = next(
                (p for p in payments if p.get("status") in {"captured", "authorized"}),
                payments[0] if payments else None,
            )
            if not captured or not captured.get("payment_id"):
                raise ProviderAPIError(
                    message="Razorpay payment not found for payment link refund",
                    provider="razorpay",
                    retryable=False,
                )
            payment_ref = captured["payment_id"]
        elif payment_ref.startswith("order_"):
            payments_response = await self._request("GET", f"/orders/{payment_ref}/payments")
            items = payments_response.get("items", [])
            captured_payment = next(
                (item for item in items if item.get("status") in {"captured", "authorized"}),
                items[0] if items else None,
            )
            if not captured_payment:
                raise ProviderAPIError(
                    message="Razorpay payment not found for order refund",
                    provider="razorpay",
                    retryable=False,
                )
            payment_ref = captured_payment["id"]

        refund_data = {
            "amount": request.amount,
        }
        if request.reason:
            refund_data["notes"] = {"reason": request.reason}

        response = await self._request(
            "POST",
            f"/payments/{payment_ref}/refund",
            json=refund_data,
        )

        return RefundResponse(
            provider_ref=response["id"],
            status=response["status"],
            raw_response=response,
        )

    async def get_refund_status(self, provider_ref: str) -> str:
        """Get refund status from Razorpay."""
        response = await self._request("GET", f"/refunds/{provider_ref}")
        return response["status"]

    def verify_webhook_signature(
        self,
        payload: bytes,
        signature: str,
        webhook_secret: Optional[str] = None,
    ) -> bool:
        """Verify Razorpay webhook signature."""
        secret = webhook_secret or self.webhook_secret
        if not secret:
            return False

        expected_signature = hmac.new(
            secret.encode("utf-8"),
            payload,
            hashlib.sha256,
        ).hexdigest()

        return hmac.compare_digest(expected_signature, signature)

    def parse_webhook_event(
        self, payload: dict[str, Any]
    ) -> tuple[str, str, str, dict[str, Any]]:
        """Parse webhook payload.

        Maps the event to our `provider_ref` (the payment link id `plink_xxx` for
        link-based payments, falling back to order_id/payment_id for legacy flows).
        """
        event_type = payload.get("event", "payment.unknown")
        wrapped = payload.get("payload", {}) or {}
        link_entity = (wrapped.get("payment_link") or {}).get("entity") or {}
        payment_entity = (wrapped.get("payment") or {}).get("entity") or {}

        # Prefer the payment_link entity for *_link.* events; fall back to
        # the payment entity (which carries payment_link_id when applicable).
        if event_type.startswith("payment_link."):
            entity = link_entity or payment_entity
            provider_ref = link_entity.get("id") or payment_entity.get("payment_link_id") or ""
        else:
            entity = payment_entity or link_entity
            provider_ref = (
                payment_entity.get("payment_link_id")
                or link_entity.get("id")
                or payment_entity.get("order_id")
                or payment_entity.get("id")
                or ""
            )

        provider_event_id = f"{event_type}:{entity.get('id', '')}"
        return (provider_event_id, event_type, provider_ref, entity)
