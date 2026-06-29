"""Tests for webhook endpoint rate limiting and signature enforcement."""

import pytest
from types import SimpleNamespace

from app.api.v1.webhooks import _get_request_ip, _enforce_webhook_rate_limit
from app.utils.exceptions import RateLimitExceededError
from tests.conftest import FakeRedis, make_fake_settings


class TestGetRequestIp:
    def test_uses_rightmost_forwarded_for(self):
        request = SimpleNamespace(
            headers={"x-forwarded-for": "spoofed.ip, 10.0.0.1, 203.0.113.50"},
            client=SimpleNamespace(host="127.0.0.1"),
        )
        assert _get_request_ip(request) == "203.0.113.50"

    def test_skips_invalid_ips(self):
        request = SimpleNamespace(
            headers={"x-forwarded-for": "not-an-ip, 1.2.3.4"},
            client=SimpleNamespace(host="127.0.0.1"),
        )
        assert _get_request_ip(request) == "1.2.3.4"

    def test_falls_back_to_client_host(self):
        request = SimpleNamespace(
            headers={},
            client=SimpleNamespace(host="192.168.1.1"),
        )
        assert _get_request_ip(request) == "192.168.1.1"

    def test_falls_back_to_unknown_when_no_client(self):
        request = SimpleNamespace(headers={}, client=None)
        assert _get_request_ip(request) == "unknown"

    def test_empty_forwarded_for_uses_client(self):
        request = SimpleNamespace(
            headers={"x-forwarded-for": ""},
            client=SimpleNamespace(host="10.0.0.1"),
        )
        assert _get_request_ip(request) == "10.0.0.1"


class TestWebhookRateLimit:
    async def test_allows_under_limit(self, monkeypatch):
        fake_redis = FakeRedis()
        monkeypatch.setattr("app.api.v1.webhooks.get_redis", lambda: fake_redis)
        monkeypatch.setattr("app.api.v1.webhooks.get_settings", lambda: make_fake_settings(webhook_rate_limit_per_ip=10))

        request = SimpleNamespace(
            headers={},
            client=SimpleNamespace(host="1.2.3.4"),
        )
        # Should not raise
        await _enforce_webhook_rate_limit(request, "tenant-1", SimpleNamespace(value="razorpay"))

    async def test_blocks_over_limit(self, monkeypatch):
        fake_redis = FakeRedis()
        monkeypatch.setattr("app.api.v1.webhooks.get_redis", lambda: fake_redis)
        monkeypatch.setattr("app.api.v1.webhooks.get_settings", lambda: make_fake_settings(webhook_rate_limit_per_ip=1))

        request = SimpleNamespace(headers={}, client=SimpleNamespace(host="1.2.3.4"))
        provider = SimpleNamespace(value="razorpay")

        await _enforce_webhook_rate_limit(request, "t1", provider)

        with pytest.raises(RateLimitExceededError):
            await _enforce_webhook_rate_limit(request, "t1", provider)

    async def test_different_tenants_have_separate_buckets(self, monkeypatch):
        fake_redis = FakeRedis()
        monkeypatch.setattr("app.api.v1.webhooks.get_redis", lambda: fake_redis)
        monkeypatch.setattr("app.api.v1.webhooks.get_settings", lambda: make_fake_settings(webhook_rate_limit_per_ip=1))

        request = SimpleNamespace(headers={}, client=SimpleNamespace(host="1.2.3.4"))
        provider = SimpleNamespace(value="razorpay")

        await _enforce_webhook_rate_limit(request, "tenant-A", provider)
        # Different tenant should have its own bucket
        await _enforce_webhook_rate_limit(request, "tenant-B", provider)
