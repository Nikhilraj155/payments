from typing import Any, Optional


class PaymentServiceError(Exception):
    """Base exception for payment service."""

    def __init__(
        self,
        message: str,
        code: str = "INTERNAL_ERROR",
        status_code: int = 500,
        details: Optional[dict[str, Any]] = None,
    ):
        self.message = message
        self.code = code
        self.status_code = status_code
        self.details = details or {}
        super().__init__(self.message)


class InvalidRequestError(PaymentServiceError):
    """Invalid request error."""

    def __init__(self, message: str, details: Optional[dict[str, Any]] = None):
        super().__init__(
            message=message,
            code="INVALID_REQUEST",
            status_code=400,
            details=details,
        )


class UnauthorizedError(PaymentServiceError):
    """Unauthorized error."""

    def __init__(self, message: str = "Invalid or missing API key"):
        super().__init__(
            message=message,
            code="UNAUTHORIZED",
            status_code=401,
        )


class ForbiddenError(PaymentServiceError):
    """Forbidden error."""

    def __init__(self, message: str = "Action not allowed"):
        super().__init__(
            message=message,
            code="FORBIDDEN",
            status_code=403,
        )


class NotFoundError(PaymentServiceError):
    """Resource not found error."""

    def __init__(self, resource: str, resource_id: Optional[str] = None):
        message = f"{resource} not found: {resource_id}" if resource_id else resource
        details = {"resource": resource}
        if resource_id:
            details["id"] = resource_id
        super().__init__(
            message=message,
            code="NOT_FOUND",
            status_code=404,
            details=details,
        )


class ConflictError(PaymentServiceError):
    """Conflict error (e.g., idempotency conflict)."""

    def __init__(self, message: str, details: Optional[dict[str, Any]] = None):
        super().__init__(
            message=message,
            code="CONFLICT",
            status_code=409,
            details=details,
        )


class PaymentFailedError(PaymentServiceError):
    """Payment processing failed."""

    def __init__(
        self,
        message: str,
        provider_code: Optional[str] = None,
        provider_message: Optional[str] = None,
    ):
        super().__init__(
            message=message,
            code="PAYMENT_FAILED",
            status_code=422,
            details={
                "provider_code": provider_code,
                "provider_message": provider_message,
            },
        )


class ProviderAPIError(PaymentServiceError):
    """Provider API error."""

    def __init__(self, message: str, provider: str, retryable: bool = True):
        super().__init__(
            message=message,
            code="PROVIDER_ERROR",
            status_code=502,
            details={"provider": provider, "retryable": retryable},
        )
        self.retryable = retryable


class ProviderUnavailableError(PaymentServiceError):
    """Provider is temporarily unavailable (circuit breaker open)."""

    def __init__(self, message: str, provider: str):
        super().__init__(
            message=message,
            code="PROVIDER_UNAVAILABLE",
            status_code=503,
            details={"provider": provider},
        )


class RateLimitError(PaymentServiceError):
    """Rate limit exceeded."""

    status_code = 429
    code = "RATE_LIMIT_EXCEEDED"


class RateLimitExceededError(PaymentServiceError):
    """Rate limit exceeded."""

    def __init__(self, retry_after: int):
        super().__init__(
            message=f"Too many requests. Please retry after {retry_after} seconds.",
            code="RATE_LIMIT_EXCEEDED",
            status_code=429,
            details={"retry_after": retry_after},
        )
        self.retry_after = retry_after


class InvalidSignatureError(PaymentServiceError):
    """Invalid payment signature."""

    def __init__(self, message: str = "Payment signature verification failed"):
        super().__init__(
            message=message,
            code="INVALID_SIGNATURE",
            status_code=400,
        )
