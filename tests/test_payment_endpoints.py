from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from app.dependencies import AuthenticatedRequest
from app.models import Payment, ReconciliationLog
from app.models.enums import PaymentListStatus, PaymentStatus, Provider
from app.api.v1.payments import (
    list_all_payments,
    list_failed_and_cancelled_payments,
    list_reconciliation_logs,
)


class FakePaymentOrchestrator:
    def __init__(self, db):
        self.db = db

    async def list_tenant_payments(self, tenant_id, statuses):
        assert tenant_id == "tenant-123"
        assert statuses == [PaymentStatus.FAILED, PaymentStatus.CANCELLED]
        return [
            Payment(
                id="pay-1",
                tenant_id=tenant_id,
                status=PaymentStatus.FAILED,
                amount=500,
                currency="INR",
                provider=Provider.RAZORPAY,
                provider_ref="order_1",
                created_at=datetime(2026, 4, 20, 10, 0, tzinfo=timezone.utc),
            )
        ]

    async def list_all_tenant_payments(
        self,
        tenant_id,
        *,
        status=None,
        from_date=None,
        to_date=None,
        limit=50,
        offset=0,
    ):
        assert tenant_id == "tenant-123"
        assert status == PaymentStatus.COMPLETED
        assert from_date == datetime(2026, 4, 1, 0, 0, tzinfo=timezone.utc)
        assert to_date == datetime(2026, 4, 30, 23, 59, tzinfo=timezone.utc)
        assert limit == 10
        assert offset == 5
        return [
            Payment(
                id="pay-2",
                tenant_id=tenant_id,
                status=PaymentStatus.COMPLETED,
                amount=900,
                currency="INR",
                provider=Provider.RAZORPAY,
                provider_ref="order_2",
                created_at=datetime(2026, 4, 21, 10, 0, tzinfo=timezone.utc),
            )
        ]


class FakePaymentOrchestratorAllStatus:
    def __init__(self, db):
        self.db = db

    async def list_all_tenant_payments(
        self,
        tenant_id,
        *,
        status=None,
        from_date=None,
        to_date=None,
        limit=50,
        offset=0,
    ):
        assert tenant_id == "tenant-123"
        assert status is None
        assert from_date is None
        assert to_date is None
        assert limit == 50
        assert offset == 0
        return [
            Payment(
                id="pay-3",
                tenant_id=tenant_id,
                status=PaymentStatus.PENDING,
                amount=250,
                currency="INR",
                provider=Provider.RAZORPAY,
                provider_ref="order_3",
                created_at=datetime(2026, 4, 22, 10, 0, tzinfo=timezone.utc),
            )
        ]


class FakeReconciliationService:
    def __init__(self, db):
        self.db = db

    async def list_tenant_reconciliation_logs(
        self,
        tenant_id,
        *,
        status=None,
        from_date=None,
        to_date=None,
        limit=50,
        offset=0,
    ):
        assert tenant_id == "tenant-123"
        assert status == PaymentStatus.COMPLETED
        assert from_date == datetime(2026, 4, 1, 0, 0, tzinfo=timezone.utc)
        assert to_date == datetime(2026, 4, 30, 23, 59, tzinfo=timezone.utc)
        assert limit == 10
        assert offset == 5
        return [
            ReconciliationLog(
                id="log-1",
                payment_id="pay-2",
                old_status=PaymentStatus.PROCESSING.value,
                new_status=PaymentStatus.COMPLETED.value,
                provider_status="captured",
                fixed_at=datetime(2026, 4, 21, 10, 0, tzinfo=timezone.utc),
                run_date=datetime(2026, 4, 21, 10, 5, tzinfo=timezone.utc),
                error=None,
            )
        ]


class FakeReconciliationServiceAllStatus:
    def __init__(self, db):
        self.db = db

    async def list_tenant_reconciliation_logs(
        self,
        tenant_id,
        *,
        status=None,
        from_date=None,
        to_date=None,
        limit=50,
        offset=0,
    ):
        assert tenant_id == "tenant-123"
        assert status is None
        assert from_date is None
        assert to_date is None
        assert limit == 50
        assert offset == 0
        return [
            ReconciliationLog(
                id="log-2",
                payment_id="pay-3",
                old_status=PaymentStatus.PENDING.value,
                new_status=PaymentStatus.PENDING.value,
                provider_status=None,
                fixed_at=datetime(2026, 4, 22, 10, 0, tzinfo=timezone.utc),
                run_date=datetime(2026, 4, 22, 10, 5, tzinfo=timezone.utc),
                error="provider timeout",
            )
        ]


@pytest.mark.asyncio
async def test_tenant_can_list_failed_and_cancelled_payments(monkeypatch):
    monkeypatch.setattr("app.api.v1.payments.PaymentOrchestrator", FakePaymentOrchestrator)
    response = await list_failed_and_cancelled_payments(
        auth=AuthenticatedRequest("key-1", "tenant-123", False, ["payments:read"]),
        db=SimpleNamespace(),
    )

    assert [item.model_dump(mode="json") if hasattr(item, "model_dump") else {
        "id": item.id,
        "status": item.status.value if hasattr(item.status, "value") else item.status,
        "amount": item.amount,
        "currency": item.currency,
        "provider": item.provider.value if hasattr(item.provider, "value") else item.provider,
        "provider_ref": item.provider_ref,
        "checkout_url": getattr(item, "checkout_url", None),
        "checkout_data": getattr(item, "checkout_data", None),
        "return_url": getattr(item, "return_url", None),
        "expires_at": getattr(item, "expires_at", None),
        "created_at": item.created_at.isoformat().replace("+00:00", "Z"),
    } for item in response] == [
        {
            "id": "pay-1",
            "status": "FAILED",
            "amount": 500,
            "currency": "INR",
            "provider": "razorpay",
            "provider_ref": "order_1",
            "checkout_url": None,
            "checkout_data": None,
            "return_url": None,
            "expires_at": None,
            "created_at": "2026-04-20T10:00:00Z",
        }
    ]


@pytest.mark.asyncio
async def test_payment_list_requires_tenant_api_key(monkeypatch):
    monkeypatch.setattr("app.api.v1.payments.PaymentOrchestrator", FakePaymentOrchestrator)
    from app.utils.exceptions import UnauthorizedError
    with pytest.raises(UnauthorizedError, match="Tenant API key required"):
        await list_failed_and_cancelled_payments(
            auth=AuthenticatedRequest("key-2", None, True, ["payments:read"]),
            db=SimpleNamespace(),
        )


@pytest.mark.asyncio
async def test_tenant_can_list_all_payments_with_duration_filter(monkeypatch):

    monkeypatch.setattr("app.api.v1.payments.PaymentOrchestrator", FakePaymentOrchestrator)
    response = await list_all_payments(
        status=PaymentListStatus.COMPLETED,
        from_date="2026-04-01T00:00:00Z",
        to_date="2026-04-30T23:59:00Z",
        limit=10,
        offset=5,
        auth=AuthenticatedRequest("key-1", "tenant-123", False, ["payments:read"]),
        db=SimpleNamespace(),
    )

    assert [item.model_dump(mode="json") if hasattr(item, "model_dump") else {
        "id": item.id,
        "status": item.status.value if hasattr(item.status, "value") else item.status,
        "amount": item.amount,
        "currency": item.currency,
        "provider": item.provider.value if hasattr(item.provider, "value") else item.provider,
        "provider_ref": item.provider_ref,
        "checkout_url": getattr(item, "checkout_url", None),
        "checkout_data": getattr(item, "checkout_data", None),
        "return_url": getattr(item, "return_url", None),
        "expires_at": getattr(item, "expires_at", None),
        "created_at": item.created_at.isoformat().replace("+00:00", "Z"),
    } for item in response] == [
        {
            "id": "pay-2",
            "status": "COMPLETED",
            "amount": 900,
            "currency": "INR",
            "provider": "razorpay",
            "provider_ref": "order_2",
            "checkout_url": None,
            "checkout_data": None,
            "return_url": None,
            "expires_at": None,
            "created_at": "2026-04-21T10:00:00Z",
        }
    ]


@pytest.mark.asyncio
async def test_tenant_can_list_all_payments_with_explicit_all_status(monkeypatch):
    monkeypatch.setattr("app.api.v1.payments.PaymentOrchestrator", FakePaymentOrchestratorAllStatus)
    response = await list_all_payments(
        status=PaymentListStatus.ALL,
        from_date=None,
        to_date=None,
        limit=50,
        offset=0,
        auth=AuthenticatedRequest("key-1", "tenant-123", False, ["payments:read"]),
        db=SimpleNamespace(),
    )

    assert [item.model_dump(mode="json") if hasattr(item, "model_dump") else {
        "id": item.id,
        "status": item.status.value if hasattr(item.status, "value") else item.status,
        "amount": item.amount,
        "currency": item.currency,
        "provider": item.provider.value if hasattr(item.provider, "value") else item.provider,
        "provider_ref": item.provider_ref,
        "checkout_url": getattr(item, "checkout_url", None),
        "checkout_data": getattr(item, "checkout_data", None),
        "return_url": getattr(item, "return_url", None),
        "expires_at": getattr(item, "expires_at", None),
        "created_at": item.created_at.isoformat().replace("+00:00", "Z"),
    } for item in response] == [
        {
            "id": "pay-3",
            "status": "PENDING",
            "amount": 250,
            "currency": "INR",
            "provider": "razorpay",
            "provider_ref": "order_3",
            "checkout_url": None,
            "checkout_data": None,
            "return_url": None,
            "expires_at": None,
            "created_at": "2026-04-22T10:00:00Z",
        }
    ]


@pytest.mark.asyncio
async def test_tenant_can_list_reconciliation_logs_with_filters(monkeypatch):
    monkeypatch.setattr("app.api.v1.payments.ReconciliationService", FakeReconciliationService)
    response = await list_reconciliation_logs(
        status=PaymentListStatus.COMPLETED,
        from_date="2026-04-01T00:00:00Z",
        to_date="2026-04-30T23:59:00Z",
        limit=10,
        offset=5,
        auth=AuthenticatedRequest("key-1", "tenant-123", False, ["payments:read"]),
        db=SimpleNamespace(),
    )

    assert [{
        "id": item.id,
        "payment_id": item.payment_id,
        "old_status": item.old_status,
        "new_status": item.new_status,
        "provider_status": item.provider_status,
        "fixed_at": item.fixed_at.isoformat().replace("+00:00", "Z"),
        "run_date": item.run_date.isoformat().replace("+00:00", "Z"),
        "error": item.error,
    } for item in response] == [
        {
            "id": "log-1",
            "payment_id": "pay-2",
            "old_status": "PROCESSING",
            "new_status": "COMPLETED",
            "provider_status": "captured",
            "fixed_at": "2026-04-21T10:00:00Z",
            "run_date": "2026-04-21T10:05:00Z",
            "error": None,
        }
    ]


@pytest.mark.asyncio
async def test_tenant_can_list_reconciliation_logs_with_explicit_all_status(monkeypatch):
    monkeypatch.setattr("app.api.v1.payments.ReconciliationService", FakeReconciliationServiceAllStatus)
    response = await list_reconciliation_logs(
        status=PaymentListStatus.ALL,
        from_date=None,
        to_date=None,
        limit=50,
        offset=0,
        auth=AuthenticatedRequest("key-1", "tenant-123", False, ["payments:read"]),
        db=SimpleNamespace(),
    )

    assert [{
        "id": item.id,
        "payment_id": item.payment_id,
        "old_status": item.old_status,
        "new_status": item.new_status,
        "provider_status": item.provider_status,
        "fixed_at": item.fixed_at.isoformat().replace("+00:00", "Z"),
        "run_date": item.run_date.isoformat().replace("+00:00", "Z"),
        "error": item.error,
    } for item in response] == [
        {
            "id": "log-2",
            "payment_id": "pay-3",
            "old_status": "PENDING",
            "new_status": "PENDING",
            "provider_status": None,
            "fixed_at": "2026-04-22T10:00:00Z",
            "run_date": "2026-04-22T10:05:00Z",
            "error": "provider timeout",
        }
    ]
