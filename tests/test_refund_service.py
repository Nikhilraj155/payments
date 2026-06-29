"""Tests for RefundService logic."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.adapters.base import RefundRequest
from app.models import Refund
from app.models.enums import PaymentStatus, Provider, RefundStatus
from app.schemas.refund import RefundCreate
from app.services.refund_service import RefundService
from app.utils.exceptions import ConflictError, InvalidRequestError
from tests.conftest import FakeDb, FakeProviderAdapter


def _make_refund_service(monkeypatch, payment_status=PaymentStatus.COMPLETED, amount=10000, total_refunded=0, provider_ref="order_123"):
    fake_adapter = FakeProviderAdapter()
    monkeypatch.setattr(
        "app.services.refund_service.get_adapter_class",
        lambda provider: lambda creds: fake_adapter,
    )
    monkeypatch.setattr(
        "app.services.refund_service.provider_circuit_breaker",
        SimpleNamespace(call=lambda provider, fn: fn()),
    )

    payment = SimpleNamespace(
        id="pay-1",
        amount=amount,
        total_refunded=total_refunded,
        status=payment_status,
        provider=Provider.RAZORPAY,
        provider_ref=provider_ref,
    )

    db = FakeDb()
    service = RefundService(db)
    service.payments = SimpleNamespace(
        get_payment=AsyncMock(return_value=payment),
    )
    service.tenants = SimpleNamespace(
        get_provider_credentials=AsyncMock(return_value={"key_id": "k", "key_secret": "s"}),
    )
    service.idempotency = SimpleNamespace(
        claim_refund_key=AsyncMock(return_value=(None, None)),
        save_refund_key=AsyncMock(),
        release_payment_key=AsyncMock(),
    )
    return service, db, payment, fake_adapter


async def test_full_refund(monkeypatch):
    service, db, payment, _ = _make_refund_service(monkeypatch)
    refund = await service.create_refund("t1", "pay-1", RefundCreate(amount=10000, reason="test"), None)

    assert isinstance(refund, Refund)
    assert refund.amount == 10000
    assert refund.reason == "test"
    assert refund.initiated_by == "api"
    assert refund.status in {RefundStatus.COMPLETED, RefundStatus.PROCESSING}
    assert payment.status == PaymentStatus.REFUNDED
    assert payment.total_refunded == 10000


async def test_partial_refund(monkeypatch):
    service, db, payment, _ = _make_refund_service(monkeypatch)
    refund = await service.create_refund("t1", "pay-1", RefundCreate(amount=5000), None)

    assert refund.amount == 5000
    assert payment.total_refunded == 5000
    assert payment.status == PaymentStatus.PARTIALLY_REFUNDED


async def test_default_amount_is_remaining(monkeypatch):
    service, db, payment, _ = _make_refund_service(monkeypatch, total_refunded=3000)
    refund = await service.create_refund("t1", "pay-1", RefundCreate(), None)

    assert refund.amount == 7000


async def test_rejects_refund_exceeding_balance(monkeypatch):
    service, db, payment, _ = _make_refund_service(monkeypatch, total_refunded=9000)

    with pytest.raises(ConflictError, match="exceeds refundable balance"):
        await service.create_refund("t1", "pay-1", RefundCreate(amount=5000), None)


async def test_rejects_refund_on_pending_payment(monkeypatch):
    service, db, payment, _ = _make_refund_service(monkeypatch, payment_status=PaymentStatus.PENDING)

    with pytest.raises(ConflictError, match="Only completed payments"):
        await service.create_refund("t1", "pay-1", RefundCreate(amount=100), None)


async def test_rejects_refund_without_provider_ref(monkeypatch):
    service, db, payment, _ = _make_refund_service(monkeypatch, provider_ref=None)

    with pytest.raises(InvalidRequestError, match="no provider reference"):
        await service.create_refund("t1", "pay-1", RefundCreate(amount=100), None)


async def test_refund_idempotency_returns_existing(monkeypatch):
    service, db, payment, _ = _make_refund_service(monkeypatch)
    existing_refund = Refund(
        id="rfnd-existing", payment_id="pay-1", amount=10000, reason="test",
        status=RefundStatus.COMPLETED, initiated_by="api",
    )
    service.idempotency.claim_refund_key = AsyncMock(return_value=(None, existing_refund))

    result = await service.create_refund("t1", "pay-1", RefundCreate(amount=10000, reason="test"), "idem-key")
    assert result.id == "rfnd-existing"


async def test_refund_with_idempotency_claim(monkeypatch):
    service, db, payment, _ = _make_refund_service(monkeypatch)
    service.idempotency.claim_refund_key = AsyncMock(return_value=("claim-123", None))

    refund = await service.create_refund("t1", "pay-1", RefundCreate(amount=10000), "idem-key")
    assert refund.amount == 10000
    service.idempotency.save_refund_key.assert_awaited_once()


async def test_refund_releases_claim_on_provider_failure(monkeypatch):
    service, db, payment, _ = _make_refund_service(monkeypatch)
    service.idempotency.claim_refund_key = AsyncMock(return_value=("claim-123", None))

    monkeypatch.setattr(
        "app.services.refund_service.provider_circuit_breaker",
        SimpleNamespace(call=AsyncMock(side_effect=RuntimeError("provider down"))),
    )

    with pytest.raises(RuntimeError, match="provider down"):
        await service.create_refund("t1", "pay-1", RefundCreate(amount=100), "idem-key")

    service.idempotency.release_payment_key.assert_awaited_once_with("claim-123")
