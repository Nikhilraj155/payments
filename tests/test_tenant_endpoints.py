"""Tests for tenant creation, provider config, and API key management."""

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.api.v1.tenants import list_tenant_payments_by_id, list_tenant_reconciliation_logs_by_id
from app.models import Payment, ReconciliationLog
from app.models.enums import PaymentListStatus, PaymentStatus, Provider
from app.schemas.tenant import (
    CreateTenantRequest,
    TenantCreate,
    TenantCreatedResponse,
    ConfigureProviderRequest,
)


# ---------------------------------------------------------------------------
# Schema validation
# ---------------------------------------------------------------------------


class TestTenantSlugValidation:
    def test_rejects_uppercase(self):
        with pytest.raises(ValidationError):
            TenantCreate(name="Test", slug="Bad-Slug")

    def test_rejects_underscore(self):
        with pytest.raises(ValidationError):
            TenantCreate(name="Test", slug="bad_slug")

    def test_rejects_spaces(self):
        with pytest.raises(ValidationError):
            TenantCreate(name="Test", slug="bad slug")

    def test_accepts_kebab_case(self):
        t = TenantCreate(name="Test", slug="good-slug-123")
        assert t.slug == "good-slug-123"

    def test_slug_patterns_match_between_schemas(self):
        p1 = CreateTenantRequest.model_fields["slug"].metadata[1].pattern
        p2 = TenantCreate.model_fields["slug"].metadata[1].pattern
        assert p1 == p2

    def test_max_length_enforced(self):
        with pytest.raises(ValidationError):
            TenantCreate(name="Test", slug="a" * 101)

    def test_accepts_max_length(self):
        t = TenantCreate(name="Test", slug="a" * 100)
        assert len(t.slug) == 100


class TestTenantCreatedResponseSchema:
    def test_includes_api_key_fields(self):
        fields = TenantCreatedResponse.model_fields
        assert "api_key" in fields
        assert "api_key_id" in fields
        assert "api_key_prefix" in fields

    def test_inherits_tenant_fields(self):
        fields = TenantCreatedResponse.model_fields
        assert "id" in fields
        assert "name" in fields
        assert "slug" in fields


class TestProviderConfigSchemas:
    def test_rejects_non_string_credential_values(self):
        with pytest.raises(ValidationError):
            ConfigureProviderRequest(
                provider="razorpay",
                credentials={"key": 123},  # int, not str
            )

    def test_accepts_valid_credentials(self):
        c = ConfigureProviderRequest(
            provider="razorpay",
            credentials={"key_id": "rzp_test", "key_secret": "secret"},
            is_default=True,
        )
        assert c.is_default is True


@pytest.mark.asyncio
async def test_can_list_tenant_payments_by_tenant_id_without_auth(monkeypatch):
    class FakeTenantService:
        def __init__(self, db):
            self.db = db

        async def get_tenant(self, tenant_id):
            return SimpleNamespace(id=tenant_id, is_active=True)

    class FakePaymentOrchestrator:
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
            assert tenant_id == "e307053a-06c8-4e9f-b272-d37c4a62203a"
            assert status == PaymentStatus.COMPLETED
            assert from_date == datetime(2026, 4, 1, 0, 0, tzinfo=timezone.utc)
            assert to_date == datetime(2026, 4, 30, 23, 59, tzinfo=timezone.utc)
            assert limit == 10
            assert offset == 0
            return [
                Payment(
                    id="pay-tenant-1",
                    tenant_id=tenant_id,
                    status=PaymentStatus.COMPLETED,
                    amount=700,
                    currency="INR",
                    provider=Provider.RAZORPAY,
                    provider_ref="order_tenant_1",
                    created_at=datetime(2026, 4, 22, 10, 0, tzinfo=timezone.utc),
                )
            ]

    monkeypatch.setattr("app.api.v1.tenants.TenantService", FakeTenantService)
    monkeypatch.setattr("app.api.v1.tenants.PaymentOrchestrator", FakePaymentOrchestrator)

    response = await list_tenant_payments_by_id(
        tenant_id="e307053a-06c8-4e9f-b272-d37c4a62203a",
        status=PaymentListStatus.COMPLETED,
        from_date="2026-04-01T00:00:00Z",
        to_date="2026-04-30T23:59:00Z",
        limit=10,
        offset=0,
        db=SimpleNamespace(),
    )

    assert [
        {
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
        }
        for item in response
    ] == [
        {
            "id": "pay-tenant-1",
            "status": "COMPLETED",
            "amount": 700,
            "currency": "INR",
            "provider": "razorpay",
            "provider_ref": "order_tenant_1",
            "checkout_url": None,
            "checkout_data": None,
            "return_url": None,
            "expires_at": None,
            "created_at": "2026-04-22T10:00:00Z",
        }
    ]


@pytest.mark.asyncio
async def test_can_list_tenant_reconciliation_logs_by_tenant_id_without_auth(monkeypatch):
    class FakeTenantService:
        def __init__(self, db):
            self.db = db

        async def get_tenant(self, tenant_id):
            return SimpleNamespace(id=tenant_id, is_active=True)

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
            assert tenant_id == "e307053a-06c8-4e9f-b272-d37c4a62203a"
            assert status == PaymentStatus.COMPLETED
            assert from_date == datetime(2026, 4, 1, 0, 0, tzinfo=timezone.utc)
            assert to_date == datetime(2026, 4, 30, 23, 59, tzinfo=timezone.utc)
            assert limit == 10
            assert offset == 0
            return [
                ReconciliationLog(
                    id="tenant-log-1",
                    payment_id="pay-tenant-1",
                    old_status=PaymentStatus.PROCESSING.value,
                    new_status=PaymentStatus.COMPLETED.value,
                    provider_status="captured",
                    fixed_at=datetime(2026, 4, 22, 10, 0, tzinfo=timezone.utc),
                    run_date=datetime(2026, 4, 22, 10, 5, tzinfo=timezone.utc),
                    error=None,
                )
            ]

    monkeypatch.setattr("app.api.v1.tenants.TenantService", FakeTenantService)
    monkeypatch.setattr("app.api.v1.tenants.ReconciliationService", FakeReconciliationService)

    response = await list_tenant_reconciliation_logs_by_id(
        tenant_id="e307053a-06c8-4e9f-b272-d37c4a62203a",
        status=PaymentListStatus.COMPLETED,
        from_date="2026-04-01T00:00:00Z",
        to_date="2026-04-30T23:59:00Z",
        limit=10,
        offset=0,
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
            "id": "tenant-log-1",
            "payment_id": "pay-tenant-1",
            "old_status": "PROCESSING",
            "new_status": "COMPLETED",
            "provider_status": "captured",
            "fixed_at": "2026-04-22T10:00:00Z",
            "run_date": "2026-04-22T10:05:00Z",
            "error": None,
        }
    ]
