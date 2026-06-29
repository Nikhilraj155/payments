"""Tests for PaymentOrchestrator service logic."""

import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.models import Payment, PaymentEvent
from app.models.enums import PaymentStatus, Provider
from app.schemas.payment import PaymentCreate, PaymentVerify
from app.services.payment_orchestrator import PaymentOrchestrator
from app.utils.exceptions import ConflictError, NotFoundError
from tests.conftest import FakeDb, FakeProviderAdapter


def _make_orchestrator(monkeypatch, db=None):
    """Wire up an orchestrator with fakes."""
    fake_adapter = FakeProviderAdapter()
    monkeypatch.setattr(
        "app.services.payment_orchestrator.get_adapter_class",
        lambda provider: lambda creds: fake_adapter,
    )
    monkeypatch.setattr(
        "app.services.payment_orchestrator.provider_circuit_breaker",
        SimpleNamespace(call=lambda provider, fn: fn()),
    )

    db = db or FakeDb()
    orch = PaymentOrchestrator(db)
    orch.tenants = SimpleNamespace(
        get_provider_credentials=AsyncMock(return_value={"key_id": "k", "key_secret": "s"}),
    )
    orch.idempotency = SimpleNamespace(
        claim_payment_key=AsyncMock(return_value=(None, None)),
        save_payment_key=AsyncMock(),
        release_payment_key=AsyncMock(),
    )
    return orch, db, fake_adapter


def _sample_payload(**overrides):
    defaults = dict(amount=10000, provider="razorpay", currency="INR", return_url="https://example.com/return")
    defaults.update(overrides)
    return PaymentCreate(**defaults)


async def test_create_payment_returns_pending(monkeypatch):
    orch, db, _ = _make_orchestrator(monkeypatch)
    payment = await orch.create_payment("tenant-1", _sample_payload(), None)

    assert isinstance(payment, Payment)
    assert payment.status == PaymentStatus.PENDING
    assert payment.amount == 10000
    assert payment.tenant_id == "tenant-1"
    assert payment.provider_ref is not None
    assert db.committed


async def test_create_payment_with_idempotency_existing(monkeypatch):
    existing = Payment(id="pay-existing", status=PaymentStatus.PENDING, amount=100)
    orch, db, _ = _make_orchestrator(monkeypatch)
    orch.idempotency.claim_payment_key = AsyncMock(return_value=(None, existing))

    result = await orch.create_payment("t", _sample_payload(), "key-1")
    assert result.id == "pay-existing"


async def test_create_payment_with_idempotency_claim(monkeypatch):
    claim_id = str(uuid.uuid4())
    orch, db, _ = _make_orchestrator(monkeypatch)
    orch.idempotency.claim_payment_key = AsyncMock(return_value=(claim_id, None))

    payment = await orch.create_payment("t", _sample_payload(), "key-1")
    assert payment.idempotency_key == "key-1"
    orch.idempotency.save_payment_key.assert_awaited_once()


async def test_create_payment_releases_claim_on_provider_failure(monkeypatch):
    claim_id = str(uuid.uuid4())
    orch, db, adapter = _make_orchestrator(monkeypatch)
    orch.idempotency.claim_payment_key = AsyncMock(return_value=(claim_id, None))

    # Make provider call fail
    monkeypatch.setattr(
        "app.services.payment_orchestrator.provider_circuit_breaker",
        SimpleNamespace(call=AsyncMock(side_effect=RuntimeError("provider down"))),
    )

    with pytest.raises(RuntimeError, match="provider down"):
        await orch.create_payment("t", _sample_payload(), "key-1")

    orch.idempotency.release_payment_key.assert_awaited_once_with(claim_id)


async def test_get_payment_validates_tenant(monkeypatch):
    orch, db, _ = _make_orchestrator(monkeypatch)
    payment = Payment(id="pay-1", tenant_id="tenant-A", status=PaymentStatus.PENDING, amount=100)
    db.added.append(payment)

    with pytest.raises(NotFoundError):
        await orch.get_payment("tenant-B", "pay-1")


async def test_get_payment_returns_matching(monkeypatch):
    orch, db, _ = _make_orchestrator(monkeypatch)
    payment = Payment(id="pay-1", tenant_id="t1", status=PaymentStatus.PENDING, amount=100)
    db.added.append(payment)

    result = await orch.get_payment("t1", "pay-1")
    assert result.id == "pay-1"


async def test_list_tenant_payments_filters_by_tenant_and_statuses(monkeypatch):
    orch, db, _ = _make_orchestrator(monkeypatch)
    cancelled = Payment(
        id="pay-cancelled",
        tenant_id="tenant-1",
        status=PaymentStatus.CANCELLED,
        amount=100,
        created_at=datetime(2026, 4, 20, 10, 0, tzinfo=timezone.utc),
    )
    failed = Payment(
        id="pay-failed",
        tenant_id="tenant-1",
        status=PaymentStatus.FAILED,
        amount=200,
        created_at=datetime(2026, 4, 20, 11, 0, tzinfo=timezone.utc),
    )
    ignored_other_tenant = Payment(
        id="pay-other-tenant",
        tenant_id="tenant-2",
        status=PaymentStatus.FAILED,
        amount=300,
        created_at=datetime(2026, 4, 20, 12, 0, tzinfo=timezone.utc),
    )
    ignored_status = Payment(
        id="pay-completed",
        tenant_id="tenant-1",
        status=PaymentStatus.COMPLETED,
        amount=400,
        created_at=datetime(2026, 4, 20, 13, 0, tzinfo=timezone.utc),
    )
    result_rows = [failed, cancelled, ignored_other_tenant, ignored_status]
    db._execute_results.append(
        SimpleNamespace(
            scalars=lambda: SimpleNamespace(all=lambda: result_rows),
        )
    )

    payments = await orch.list_tenant_payments(
        "tenant-1",
        [PaymentStatus.FAILED, PaymentStatus.CANCELLED],
    )

    assert [payment.id for payment in payments] == ["pay-failed", "pay-cancelled"]


async def test_cancel_pending_payment(monkeypatch):
    orch, db, _ = _make_orchestrator(monkeypatch)
    payment = Payment(id="pay-1", tenant_id="t1", status=PaymentStatus.PENDING, amount=100)
    orch.get_payment = AsyncMock(return_value=payment)

    from app.schemas.payment import CancelPaymentRequest
    result = await orch.cancel_payment("t1", "pay-1", CancelPaymentRequest(reason="test"))
    assert result.status == PaymentStatus.CANCELLED


async def test_cancel_completed_without_refund_flag_raises(monkeypatch):
    orch, db, _ = _make_orchestrator(monkeypatch)
    payment = Payment(id="pay-1", tenant_id="t1", status=PaymentStatus.COMPLETED, amount=100, total_refunded=0)
    orch.get_payment = AsyncMock(return_value=payment)

    from app.schemas.payment import CancelPaymentRequest
    with pytest.raises(ConflictError, match="refund_if_paid"):
        await orch.cancel_payment("t1", "pay-1", CancelPaymentRequest(reason="test"))


async def test_cancel_already_cancelled_is_idempotent(monkeypatch):
    orch, db, _ = _make_orchestrator(monkeypatch)
    payment = Payment(id="pay-1", tenant_id="t1", status=PaymentStatus.CANCELLED, amount=100)
    orch.get_payment = AsyncMock(return_value=payment)

    from app.schemas.payment import CancelPaymentRequest
    result = await orch.cancel_payment("t1", "pay-1", CancelPaymentRequest())
    assert result.status == PaymentStatus.CANCELLED


async def test_mark_webhook_verified_completes_when_both_verified(monkeypatch):
    orch, db, _ = _make_orchestrator(monkeypatch)
    # Simulate webhook delivery service
    monkeypatch.setattr(
        "app.services.payment_orchestrator.WebhookDeliveryService",
        lambda db: SimpleNamespace(enqueue_payment_webhook=AsyncMock()),
    )
    payment = Payment(
        id="pay-1", tenant_id="t1", status=PaymentStatus.PROCESSING,
        amount=100, api_verified=True, webhook_verified=False,
        webhook_url="https://example.com/hook",
    )

    result = await orch.mark_webhook_verified(payment, "captured", {"status": "captured"})
    assert result.status == PaymentStatus.COMPLETED
    assert result.webhook_verified is True
    assert result.completed_at is not None


async def test_mark_webhook_verified_stays_processing_without_api(monkeypatch):
    orch, db, _ = _make_orchestrator(monkeypatch)
    payment = Payment(
        id="pay-1", tenant_id="t1", status=PaymentStatus.PENDING,
        amount=100, api_verified=False, webhook_verified=False,
    )

    result = await orch.mark_webhook_verified(payment, "captured", {})
    assert result.status == PaymentStatus.PROCESSING
    assert result.webhook_verified is True


async def test_mark_webhook_verified_fails_on_failed_status(monkeypatch):
    orch, db, _ = _make_orchestrator(monkeypatch)
    payment = Payment(
        id="pay-1", tenant_id="t1", status=PaymentStatus.PENDING,
        amount=100, api_verified=False, webhook_verified=False,
    )

    result = await orch.mark_webhook_verified(payment, "failed", {})
    assert result.status == PaymentStatus.FAILED
