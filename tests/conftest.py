"""Shared test fixtures and helpers."""

import hashlib
import hmac
import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any

import pytest

from app.adapters.base import (
    PaymentProviderAdapter,
    PaymentRequest,
    PaymentResponse,
    RefundRequest,
    RefundResponse,
    VerificationRequest,
)
from app.models.enums import (
    Environment,
    PaymentStatus,
    Provider,
    RefundStatus,
    WebhookDeliveryStatus,
)


# ---------------------------------------------------------------------------
# Fake Redis
# ---------------------------------------------------------------------------


class FakeRedis:
    """In-memory Redis replacement for tests."""

    def __init__(self):
        self._data: dict[str, Any] = {}

    async def incr(self, key: str) -> int:
        self._data[key] = self._data.get(key, 0) + 1
        return self._data[key]

    async def expire(self, key: str, seconds: int) -> None:
        pass

    async def expireat(self, key: str, timestamp: int) -> None:
        pass

    async def hgetall(self, key: str) -> dict:
        return self._data.get(key, {})

    async def hset(self, key: str, field: str | None = None, value: str | None = None, mapping: dict | None = None, **kwargs) -> None:
        bucket = self._data.setdefault(key, {})
        if mapping:
            bucket.update(mapping)
        if field is not None:
            bucket[field] = value

    async def hincrby(self, key: str, field: str, amount: int = 1) -> int:
        bucket = self._data.setdefault(key, {})
        bucket[field] = int(bucket.get(field, 0)) + amount
        return bucket[field]

    async def get(self, key: str) -> Any:
        return self._data.get(key)

    async def set(self, key: str, value: Any, **kwargs) -> None:
        self._data[key] = value

    async def ping(self) -> bool:
        return True

    async def aclose(self) -> None:
        pass


# ---------------------------------------------------------------------------
# Fake Provider Adapter
# ---------------------------------------------------------------------------


class FakeProviderAdapter(PaymentProviderAdapter):
    provider = Provider.RAZORPAY

    def __init__(self, credentials: dict[str, Any] | None = None):
        creds = credentials or {"key_id": "test_key", "key_secret": "test_secret", "webhook_secret": "test_webhook_secret"}
        super().__init__(creds)
        self.key_secret = creds.get("key_secret", "test_secret")
        self.webhook_secret = creds.get("webhook_secret", self.key_secret)

    async def create_payment(self, request: PaymentRequest) -> PaymentResponse:
        order_id = f"order_fake_{uuid.uuid4().hex[:8]}"
        return PaymentResponse(
            provider_ref=order_id,
            checkout_url=f"https://checkout.test/{order_id}",
            status="created",
            raw_response={"id": order_id, "status": "created"},
        )

    async def verify_payment(self, request: VerificationRequest) -> bool:
        order_id = request.provider_data.get("razorpay_order_id", "")
        payment_id = request.provider_data.get("razorpay_payment_id", "")
        signature = request.provider_data.get("razorpay_signature", "")
        if not all([order_id, payment_id, signature]):
            return False
        expected = hmac.new(
            self.key_secret.encode(), f"{order_id}|{payment_id}".encode(), hashlib.sha256
        ).hexdigest()
        return hmac.compare_digest(expected, signature)

    async def get_payment_status(self, provider_ref: str) -> str:
        return "captured"

    async def refund_payment(self, request: RefundRequest) -> RefundResponse:
        return RefundResponse(
            provider_ref=f"rfnd_fake_{uuid.uuid4().hex[:8]}",
            status="processed",
            raw_response={"status": "processed", "amount": request.amount},
        )

    async def get_refund_status(self, provider_ref: str) -> str:
        return "processed"

    def verify_webhook_signature(self, payload: bytes, signature: str, webhook_secret: str | None = None) -> bool:
        secret = webhook_secret or self.webhook_secret
        expected = hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, signature)

    def parse_webhook_event(self, payload: dict[str, Any]) -> tuple[str, str, str, dict[str, Any]]:
        entity = payload["payload"]["payment"]["entity"]
        event_id = f"{payload['event']}:{entity['id']}"
        return event_id, payload["event"], entity["order_id"], entity


# ---------------------------------------------------------------------------
# Fake DB
# ---------------------------------------------------------------------------


@dataclass
class FakeDb:
    """Minimal async session replacement for unit tests."""

    added: list = field(default_factory=list)
    committed: bool = False
    rolled_back: bool = False
    _execute_results: list = field(default_factory=list)

    def add(self, obj):
        self.added.append(obj)

    async def commit(self):
        self.committed = True

    async def rollback(self):
        self.rolled_back = True

    async def flush(self):
        # Simulate assigning IDs
        for obj in self.added:
            if hasattr(obj, "id") and obj.id is None:
                obj.id = str(uuid.uuid4())
            if hasattr(obj, "created_at") and obj.created_at is None:
                obj.created_at = datetime.now(timezone.utc)

    async def refresh(self, obj):
        if hasattr(obj, "created_at") and obj.created_at is None:
            obj.created_at = datetime.now(timezone.utc)
        if hasattr(obj, "updated_at") and obj.updated_at is None:
            obj.updated_at = datetime.now(timezone.utc)

    async def get(self, model, id_):
        for obj in self.added:
            if hasattr(obj, "id") and obj.id == id_:
                return obj
        return None

    async def execute(self, stmt):
        if self._execute_results:
            return self._execute_results.pop(0)
        return SimpleNamespace(scalar_one_or_none=lambda: None, scalars=lambda: SimpleNamespace(all=lambda: [], first=lambda: None))


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def make_fake_settings(**overrides):
    """Build a fake settings object for monkeypatching."""
    defaults = {
        "redis_url": "redis://localhost:6379/0",
        "rate_limit_per_key": 100,
        "rate_limit_window_seconds": 60,
        "webhook_rate_limit_per_ip": 120,
        "tenant_create_rate_limit_per_ip": 5,
        "stripe_webhook_tolerance_seconds": 300,
        "max_request_body_bytes": 1_048_576,
        "request_log_retention_days": 30,
    }
    defaults.update(overrides)
    return type("Settings", (), defaults)()


def sign_webhook(secret: str, payload: dict) -> tuple[bytes, str]:
    body = json.dumps(payload).encode()
    sig = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return body, sig


@pytest.fixture
def fake_redis():
    return FakeRedis()


@pytest.fixture
def fake_db():
    return FakeDb()
