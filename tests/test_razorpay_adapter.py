"""Tests for Razorpay adapter — signature verification and event parsing."""

import hashlib
import hmac
import json

from app.adapters.razorpay_adapter import RazorpayAdapter


def _make_adapter():
    return RazorpayAdapter({
        "key_id": "rzp_test_123",
        "key_secret": "test_secret_key",
        "webhook_secret": "test_webhook_secret",
    })


class TestRazorpayWebhookSignature:
    def test_valid_signature_passes(self):
        adapter = _make_adapter()
        payload = json.dumps({"event": "payment.captured"}).encode()
        sig = hmac.new(b"test_webhook_secret", payload, hashlib.sha256).hexdigest()

        assert adapter.verify_webhook_signature(payload, sig) is True

    def test_invalid_signature_fails(self):
        adapter = _make_adapter()
        payload = json.dumps({"event": "payment.captured"}).encode()

        assert adapter.verify_webhook_signature(payload, "bad_signature") is False

    def test_empty_signature_fails(self):
        adapter = _make_adapter()
        payload = json.dumps({"event": "test"}).encode()

        assert adapter.verify_webhook_signature(payload, "") is False

    def test_custom_webhook_secret(self):
        adapter = _make_adapter()
        payload = b'{"test": true}'
        custom_secret = "custom_secret"
        sig = hmac.new(custom_secret.encode(), payload, hashlib.sha256).hexdigest()

        assert adapter.verify_webhook_signature(payload, sig, webhook_secret=custom_secret) is True


class TestRazorpayEventParsing:
    def test_parses_payment_captured(self):
        adapter = _make_adapter()
        payload = {
            "event": "payment.captured",
            "payload": {
                "payment": {
                    "entity": {
                        "id": "pay_abc123",
                        "order_id": "order_xyz789",
                        "status": "captured",
                        "amount": 50000,
                    }
                }
            },
        }

        event_id, event_type, provider_ref, event_data = adapter.parse_webhook_event(payload)
        assert event_type == "payment.captured"
        assert provider_ref == "order_xyz789"
        assert event_data["status"] == "captured"
        assert "pay_abc123" in event_id

    def test_parses_payment_failed(self):
        adapter = _make_adapter()
        payload = {
            "event": "payment.failed",
            "payload": {
                "payment": {
                    "entity": {
                        "id": "pay_fail123",
                        "order_id": "order_fail789",
                        "status": "failed",
                    }
                }
            },
        }

        event_id, event_type, provider_ref, event_data = adapter.parse_webhook_event(payload)
        assert event_type == "payment.failed"
        assert event_data["status"] == "failed"


class TestRazorpayPaymentVerification:
    """Test the HMAC signature verification for payment callbacks."""

    def _make_signature(self, order_id: str, payment_id: str, secret: str = "test_secret_key") -> str:
        message = f"{order_id}|{payment_id}".encode()
        return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()

    async def test_valid_verification(self):
        from app.adapters.base import VerificationRequest

        adapter = _make_adapter()
        order_id = "order_test_001"
        payment_id = "pay_test_001"
        sig = self._make_signature(order_id, payment_id)

        request = VerificationRequest(
            payment_id="internal-id",
            provider_ref=order_id,
            provider_data={
                "razorpay_order_id": order_id,
                "razorpay_payment_id": payment_id,
                "razorpay_signature": sig,
            },
        )
        result = await adapter.verify_payment(request)
        assert result is True

    async def test_invalid_signature_fails_verification(self):
        from app.adapters.base import VerificationRequest

        adapter = _make_adapter()
        request = VerificationRequest(
            payment_id="internal-id",
            provider_ref="order_test",
            provider_data={
                "razorpay_order_id": "order_test",
                "razorpay_payment_id": "pay_test",
                "razorpay_signature": "totally_wrong",
            },
        )
        result = await adapter.verify_payment(request)
        assert result is False
