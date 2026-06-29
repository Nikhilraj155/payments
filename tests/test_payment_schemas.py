"""Tests for payment and refund schema validation."""

import pytest
from pydantic import ValidationError

from app.schemas.payment import CreatePaymentRequest, PaymentCreate, CancelPaymentRequest
from app.schemas.refund import RefundCreate


class TestPaymentAmountValidation:
    def test_rejects_zero(self):
        with pytest.raises(ValidationError):
            PaymentCreate(amount=0, provider="razorpay", return_url="https://x.com")

    def test_rejects_negative(self):
        with pytest.raises(ValidationError):
            PaymentCreate(amount=-100, provider="razorpay", return_url="https://x.com")

    def test_accepts_minimum(self):
        p = PaymentCreate(amount=1, provider="razorpay", return_url="https://x.com")
        assert p.amount == 1

    def test_rejects_above_cap(self):
        with pytest.raises(ValidationError):
            CreatePaymentRequest(amount=100_000_000_01, currency="INR", return_url="https://x.com")

    def test_accepts_max_allowed(self):
        p = CreatePaymentRequest(amount=100_000_000_00, currency="INR", return_url="https://x.com")
        assert p.amount == 100_000_000_00

    def test_both_schemas_enforce_cap(self):
        with pytest.raises(ValidationError):
            PaymentCreate(amount=100_000_000_01, provider="razorpay", return_url="https://x.com")


class TestPaymentCurrencyValidation:
    def test_defaults_to_inr(self):
        p = PaymentCreate(amount=100, provider="razorpay", return_url="https://x.com")
        assert p.currency == "INR"

    def test_rejects_too_short(self):
        with pytest.raises(ValidationError):
            PaymentCreate(amount=100, provider="razorpay", currency="IN", return_url="https://x.com")


class TestRefundCreateValidation:
    def test_rejects_empty_reason(self):
        with pytest.raises(ValidationError):
            RefundCreate(reason="   ")

    def test_accepts_none_reason(self):
        r = RefundCreate()
        assert r.reason is None

    def test_strips_reason_whitespace(self):
        r = RefundCreate(reason="  customer request  ")
        assert r.reason == "customer request"

    def test_amount_must_be_positive(self):
        with pytest.raises(ValidationError):
            RefundCreate(amount=0)

    def test_amount_is_optional(self):
        r = RefundCreate()
        assert r.amount is None


class TestCancelPaymentRequest:
    def test_defaults(self):
        c = CancelPaymentRequest()
        assert c.reason is None
        assert c.refund_if_paid is False

    def test_reason_max_length(self):
        with pytest.raises(ValidationError):
            CancelPaymentRequest(reason="x" * 256)
