"""Tests for exception hierarchy."""

from app.utils.exceptions import (
    ConflictError,
    ForbiddenError,
    InvalidRequestError,
    NotFoundError,
    PaymentFailedError,
    PaymentServiceError,
    ProviderAPIError,
    ProviderUnavailableError,
    RateLimitExceededError,
    UnauthorizedError,
)


class TestExceptionStatusCodes:
    def test_invalid_request(self):
        exc = InvalidRequestError("bad input")
        assert exc.status_code == 400
        assert exc.code == "INVALID_REQUEST"

    def test_unauthorized(self):
        exc = UnauthorizedError("no key")
        assert exc.status_code == 401
        assert exc.code == "UNAUTHORIZED"

    def test_forbidden(self):
        exc = ForbiddenError("not allowed")
        assert exc.status_code == 403

    def test_not_found(self):
        exc = NotFoundError("missing")
        assert exc.status_code == 404

    def test_conflict(self):
        exc = ConflictError("duplicate")
        assert exc.status_code == 409
        assert exc.code == "CONFLICT"

    def test_payment_failed(self):
        exc = PaymentFailedError("declined")
        assert exc.status_code == 422

    def test_rate_limit(self):
        exc = RateLimitExceededError(60)
        assert exc.status_code == 429
        assert exc.code == "RATE_LIMIT_EXCEEDED"
        assert "60" in exc.message

    def test_provider_api_error(self):
        exc = ProviderAPIError("timeout", provider="stripe", retryable=True)
        assert exc.status_code == 502
        assert exc.details["provider"] == "stripe"
        assert exc.details["retryable"] is True

    def test_provider_unavailable(self):
        exc = ProviderUnavailableError("circuit open", "razorpay")
        assert exc.status_code == 503

    def test_base_class(self):
        exc = PaymentServiceError("generic", code="CUSTOM", status_code=418)
        assert exc.status_code == 418
        assert exc.code == "CUSTOM"
        assert exc.message == "generic"

    def test_conflict_with_details(self):
        exc = ConflictError("dup", {"field": "slug"})
        assert exc.details == {"field": "slug"}
