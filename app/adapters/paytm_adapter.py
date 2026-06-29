import json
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
from app.models.enums import Provider
from app.utils.exceptions import ProviderAPIError


class PaytmAdapter(PaymentProviderAdapter):
    """Paytm payment provider adapter with real HTTP calls."""

    provider = Provider.PAYTM
    PROD_URL = "https://securegw.paytm.in"
    STAGING_URL = "https://securegw-stage.paytm.in"

    def __init__(self, credentials: dict[str, Any]):
        super().__init__(credentials)
        try:
            import paytmchecksum  # noqa: F401
        except ImportError:
            raise ImportError(
                "The 'paytmchecksum' package is required for the Paytm adapter. "
                "Install it with: pip install paytmchecksum"
            )
        self.merchant_id = credentials.get("merchant_id") or ""
        self.merchant_key = credentials.get("merchant_key") or ""
        if not self.merchant_id or not self.merchant_key:
            raise ValueError("Paytm adapter requires non-empty 'merchant_id' and 'merchant_key' credentials")
        self.webhook_secret = credentials.get("webhook_secret")
        env = credentials.get("environment", "production").lower()
        self.BASE_URL = self.STAGING_URL if env in {"test", "staging"} else self.PROD_URL

    async def _request(
        self,
        method: str,
        endpoint: str,
        data: Optional[dict] = None,
    ) -> dict[str, Any]:
        """Make authenticated request to Paytm API."""
        async with httpx.AsyncClient() as client:
            try:
                response = await client.request(
                    method=method,
                    url=f"{self.BASE_URL}{endpoint}",
                    json=data,
                    headers={
                        "Content-Type": "application/json",
                        "X-Merchant-ID": self.merchant_id,
                    },
                    timeout=30.0,
                )
                response.raise_for_status()
                return response.json()
            except httpx.TimeoutException:
                raise ProviderAPIError(
                    message="Paytm API timeout",
                    provider="paytm",
                    retryable=True,
                )
            except httpx.HTTPStatusError as e:
                retryable = e.response.status_code >= 500 or e.response.status_code == 429
                raise ProviderAPIError(
                    message=f"Paytm API error: {e.response.text}",
                    provider="paytm",
                    retryable=retryable,
                )

    async def create_payment(self, request: PaymentRequest) -> PaymentResponse:
        """Create a Paytm order."""
        order_id = str(request.metadata.get("order_id", uuid.uuid4()))
        order_data = {
            "head": {
                "signature": "",
            },
            "body": {
                "requestType": "Payment",
                "mid": self.merchant_id,
                "websiteName": "DEFAULT",
                "orderId": order_id,
                "amount": f"{request.amount // 100}.{request.amount % 100:02d}",  # Convert paise to rupees
                "currency": request.currency,
                "email": request.customer_email,
                "mobile": request.customer_phone,
                "callbackUrl": request.return_url,
            },
        }
        self._sign_paytm_payload(order_data)

        response = await self._request("POST", "/theia/api/v1/initiateTransaction", data=order_data)

        checkout_url = f"{self.BASE_URL}/theia/api/v1/showPaymentPage?mid={self.merchant_id}&orderId={order_id}"

        return PaymentResponse(
            provider_ref=order_id,
            checkout_url=checkout_url,
            status=response.get("body", {}).get("resultInfo", {}).get("resultStatus", "INITIATED"),
            raw_response=response,
        )

    async def verify_payment(self, request: VerificationRequest) -> bool:
        """Verify Paytm payment by fetching transaction status."""
        try:
            response = await self._request(
                "POST",
                "/v2/order/status",
                data=self._signed_body({"mid": self.merchant_id, "orderId": request.provider_ref}),
            )
            return response.get("body", {}).get("resultInfo", {}).get("resultStatus") == "TXN_SUCCESS"
        except ProviderAPIError:
            return False

    async def get_payment_status(self, provider_ref: str) -> str:
        """Get transaction status from Paytm."""
        response = await self._request(
            "POST",
            "/v2/order/status",
            data=self._signed_body({"mid": self.merchant_id, "orderId": provider_ref}),
        )
        return response.get("body", {}).get("resultInfo", {}).get("resultStatus", "PENDING")

    async def refund_payment(self, request: RefundRequest) -> RefundResponse:
        """Create a refund in Paytm."""
        refund_data = {
            "mid": self.merchant_id,
            "orderId": request.provider_payment_ref,
            "refundAmount": f"{request.amount // 100}.{request.amount % 100:02d}",  # Convert paise to rupees
            "txnId": "",  # Paytm might require this
        }

        response = await self._request("POST", "/v2/refund/initiate", data=self._signed_body(refund_data))

        return RefundResponse(
            provider_ref=response.get("body", {}).get("refId", ""),
            status=response.get("body", {}).get("resultInfo", {}).get("resultStatus", "PENDING"),
            raw_response=response,
        )

    async def get_refund_status(self, provider_ref: str) -> str:
        """Get refund status from Paytm."""
        response = await self._request("GET", f"/v2/refund/status/{provider_ref}")
        return response.get("body", {}).get("resultInfo", {}).get("resultStatus", "PENDING")

    def verify_webhook_signature(
        self,
        payload: bytes,
        signature: str,
        webhook_secret: Optional[str] = None,
    ) -> bool:
        """Verify Paytm checksum signatures."""
        secret = webhook_secret or self.webhook_secret
        if not secret or not signature:
            return False

        from paytmchecksum import PaytmChecksum

        try:
            params = json.loads(payload.decode("utf-8"))
        except json.JSONDecodeError:
            return False

        checksum = params.pop("CHECKSUMHASH", signature)
        try:
            return bool(PaytmChecksum.verifySignature(params, secret, checksum))
        except Exception:
            return False

    def _signed_body(self, body: dict[str, Any]) -> dict[str, Any]:
        payload = {"head": {"signature": ""}, "body": body}
        self._sign_paytm_payload(payload)
        return payload

    def _sign_paytm_payload(self, payload: dict[str, Any]) -> None:
        from paytmchecksum import PaytmChecksum

        payload["head"]["signature"] = PaytmChecksum.generateSignature(
            json.dumps(payload["body"], separators=(",", ":")),
            self.merchant_key,
        )

    def parse_webhook_event(
        self, payload: dict[str, Any]
    ) -> tuple[str, str, str, dict[str, Any]]:
        """Parse webhook payload."""
        event_id = payload.get("TXNID") or payload.get("ORDERID", "")
        event_type = "payment.status"
        provider_ref = payload.get("ORDERID")

        return (event_id, event_type, provider_ref, payload)
