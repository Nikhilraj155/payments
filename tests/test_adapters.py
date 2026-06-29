import hashlib
import hmac
import json
import time

from app.adapters.stripe_adapter import StripeAdapter
from app.adapters.base import RefundRequest


def _stripe_signature(secret: str, payload: bytes, timestamp: int) -> str:
    signed_payload = f"{timestamp}.".encode("utf-8") + payload
    digest = hmac.new(secret.encode("utf-8"), signed_payload, hashlib.sha256).hexdigest()
    return f"t={timestamp},v1={digest}"


def test_stripe_webhook_signature_validates_signed_payload():
    secret = "whsec_test_secret"
    payload = b'{"id":"evt_123","type":"checkout.session.completed"}'
    timestamp = int(time.time())
    signature = _stripe_signature(secret, payload, timestamp)

    adapter = StripeAdapter({"secret_key": "sk_test_123", "webhook_secret": secret})

    assert adapter.verify_webhook_signature(payload, signature) is True
    assert adapter.verify_webhook_signature(payload + b"tampered", signature) is False


def test_stripe_webhook_uses_checkout_session_id_for_payment_lookup():
    adapter = StripeAdapter({"secret_key": "sk_test_123", "webhook_secret": "whsec_test_secret"})
    payload = {
        "id": "evt_123",
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": "cs_test_123",
                "payment_intent": "pi_123",
                "payment_status": "paid",
            }
        },
    }

    event_id, event_type, provider_payment_id, parsed = adapter.parse_webhook_event(payload)

    assert event_id == "evt_123"
    assert event_type == "checkout.session.completed"
    assert provider_payment_id == "cs_test_123"
    assert parsed["payment_status"] == "paid"


async def test_stripe_refund_resolves_checkout_session_to_payment_intent():
    adapter = StripeAdapter({"secret_key": "sk_test_123", "webhook_secret": "whsec_test_secret"})
    calls = []

    async def fake_request(method, endpoint, data=None):
        calls.append((method, endpoint, data))
        if endpoint == "/checkout/sessions/cs_test_123":
            return {"payment_intent": "pi_123"}
        if endpoint == "/refunds":
            return {"id": "re_123", "status": "succeeded"}
        raise AssertionError(f"Unexpected endpoint: {endpoint}")

    adapter._request = fake_request

    refund = await adapter.refund_payment(
        RefundRequest(provider_payment_ref="cs_test_123", amount=500, reason=None)
    )

    assert refund.provider_ref == "re_123"
    assert calls[-1] == ("POST", "/refunds", {"payment_intent": "pi_123", "amount": 500})
