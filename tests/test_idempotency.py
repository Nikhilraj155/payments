"""Tests for idempotency service logic."""

import pytest

from app.services.idempotency_service import IdempotencyService
from app.utils.exceptions import ConflictError


class TestValidateIdempotencyPayload:
    def test_matching_payload_passes(self):
        existing = _fake_refund(amount=1000, reason="test")
        # Should not raise
        IdempotencyService.validate_idempotency_payload(existing, 1000, "test")

    def test_different_amount_raises(self):
        existing = _fake_refund(amount=1000, reason="test")
        with pytest.raises(ConflictError, match="different request payload"):
            IdempotencyService.validate_idempotency_payload(existing, 500, "test")

    def test_different_reason_raises(self):
        existing = _fake_refund(amount=1000, reason="original")
        with pytest.raises(ConflictError, match="different request payload"):
            IdempotencyService.validate_idempotency_payload(existing, 1000, "changed")

    def test_none_reason_matches_none(self):
        existing = _fake_refund(amount=1000, reason=None)
        IdempotencyService.validate_idempotency_payload(existing, 1000, None)

    def test_different_payment_id_raises(self):
        existing = _fake_refund(amount=1000, reason="test", payment_id="pay-1")
        with pytest.raises(ConflictError):
            IdempotencyService.validate_idempotency_payload(
                existing, 1000, "test", payment_id="pay-2"
            )

    def test_different_initiated_by_raises(self):
        existing = _fake_refund(amount=1000, reason="test", initiated_by="api")
        with pytest.raises(ConflictError):
            IdempotencyService.validate_idempotency_payload(
                existing, 1000, "test", initiated_by="webhook"
            )

    def test_matching_optional_fields_passes(self):
        existing = _fake_refund(amount=1000, reason="test", payment_id="pay-1", initiated_by="api")
        IdempotencyService.validate_idempotency_payload(
            existing, 1000, "test", payment_id="pay-1", initiated_by="api"
        )

    def test_provider_data_mismatch_raises(self):
        existing = _fake_refund(amount=1000, reason="test", provider_data={"ref": "A"})
        with pytest.raises(ConflictError):
            IdempotencyService.validate_idempotency_payload(
                existing, 1000, "test", provider_data={"ref": "B"}
            )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _fake_refund(**kwargs):
    from types import SimpleNamespace
    defaults = {"amount": 0, "reason": None, "payment_id": None, "initiated_by": None, "provider_data": None}
    defaults.update(kwargs)
    return SimpleNamespace(**defaults)
