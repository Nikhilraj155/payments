"""Tests for webhook delivery service with backoff."""

import pytest
from datetime import datetime, timedelta, timezone

from app.services.webhook_delivery_service import BACKOFF_SECONDS, _next_backoff, WebhookDeliveryService


class TestBackoffSchedule:
    def test_first_attempt_is_1_minute(self):
        assert _next_backoff(0).total_seconds() == 60

    def test_second_attempt_is_5_minutes(self):
        assert _next_backoff(1).total_seconds() == 300

    def test_third_attempt_is_15_minutes(self):
        assert _next_backoff(2).total_seconds() == 900

    def test_fourth_attempt_is_30_minutes(self):
        assert _next_backoff(3).total_seconds() == 1800

    def test_fifth_attempt_is_1_hour(self):
        assert _next_backoff(4).total_seconds() == 3600

    def test_beyond_max_clamps_to_last(self):
        assert _next_backoff(100).total_seconds() == 3600

    def test_schedule_is_monotonically_increasing(self):
        for i in range(len(BACKOFF_SECONDS) - 1):
            assert BACKOFF_SECONDS[i] < BACKOFF_SECONDS[i + 1]


class TestWebhookUrlValidation:
    async def test_rejects_non_http(self):
        with pytest.raises(ValueError, match="http or https"):
            await WebhookDeliveryService._validate_webhook_url("ftp://example.com/hook")

    async def test_rejects_localhost(self):
        with pytest.raises(ValueError, match="localhost"):
            await WebhookDeliveryService._validate_webhook_url("http://localhost:3000/hook")

    async def test_rejects_private_ip(self):
        with pytest.raises(ValueError, match="private or loopback"):
            await WebhookDeliveryService._validate_webhook_url("http://192.168.1.1/hook")

    async def test_rejects_loopback_ip(self):
        with pytest.raises(ValueError, match="private or loopback"):
            await WebhookDeliveryService._validate_webhook_url("http://127.0.0.1/hook")

    async def test_rejects_no_hostname(self):
        with pytest.raises(ValueError, match="hostname"):
            await WebhookDeliveryService._validate_webhook_url("http:///path")

    async def test_accepts_public_ip(self):
        # Should not raise — 8.8.8.8 is a public IP
        await WebhookDeliveryService._validate_webhook_url("https://8.8.8.8/hook")
