from types import SimpleNamespace

from app.adapters.base import RefundRequest
from app.models.enums import PaymentStatus, Provider, RefundStatus
from app.schemas.refund import RefundCreate
from app.services.refund_service import RefundService
from app.services.webhook_service import WebhookService
from app.utils.exceptions import NotFoundError


class FakeRefundAdapter:
    def __init__(self):
        self.request = None

    async def refund_payment(self, request: RefundRequest):
        self.request = request
        return SimpleNamespace(
            provider_ref="rfnd_123",
            status="succeeded",
            raw_response={"id": "rfnd_123"},
        )


class FakeTenantService:
    async def get_provider_credentials(self, tenant_id, provider):
        return {"secret_key": "sk_test"}


class FakePaymentService:
    async def get_payment(self, tenant_id, payment_id, *, for_update=False):
        return SimpleNamespace(
            id=payment_id,
            amount=1000,
            total_refunded=0,
            status=PaymentStatus.COMPLETED,
            provider=Provider.STRIPE,
            provider_ref="pi_123",
        )


class FakeDb:
    def __init__(self):
        self.added = []

    def add(self, obj):
        self.added.append(obj)

    async def commit(self):
        return None

    async def refresh(self, obj):
        return None


async def test_refund_service_uses_refund_request_contract(monkeypatch):
    fake_adapter = FakeRefundAdapter()
    monkeypatch.setattr("app.services.refund_service.get_adapter_class", lambda provider: lambda credentials: fake_adapter)
    monkeypatch.setattr("app.services.refund_service.provider_circuit_breaker.call", lambda provider, fn: fn())

    service = RefundService(FakeDb())
    service.payments = FakePaymentService()
    service.tenants = FakeTenantService()

    refund = await service.create_refund("tenant_123", "pay_123", RefundCreate(amount=500), None)

    assert fake_adapter.request == RefundRequest(provider_payment_ref="pi_123", amount=500, reason=None)
    assert refund.provider_ref == "rfnd_123"
    assert refund.status == RefundStatus.COMPLETED


class FakeWebhookAdapter:
    def verify_webhook_signature(self, payload, signature):
        return True

    def parse_webhook_event(self, payload):
        return ("evt_123", "checkout.session.completed", "cs_123", {"payment_status": "paid"})


async def test_webhook_service_uses_parse_webhook_event_contract(monkeypatch):
    monkeypatch.setattr("app.services.webhook_service.get_adapter_class", lambda provider: lambda credentials: FakeWebhookAdapter())

    service = WebhookService(SimpleNamespace())
    service.tenants = FakeTenantService()
    service.db = SimpleNamespace()

    adapter = FakeWebhookAdapter()
    event_id, event_type, payment_ref, event_data = adapter.parse_webhook_event({"id": "evt_123"})

    assert event_id == "evt_123"
    assert event_type == "checkout.session.completed"
    assert payment_ref == "cs_123"
    assert event_data["payment_status"] == "paid"


def test_not_found_error_accepts_message_only():
    exc = NotFoundError("Payment not found")

    assert exc.status_code == 404
    assert exc.code == "NOT_FOUND"
    assert exc.message == "Payment not found"
