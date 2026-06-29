from datetime import datetime
from typing import Any, Generic, Optional, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class BaseSchema(BaseModel):
    """Base schema with common configuration."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
    )


class ErrorDetail(BaseModel):
    """Error detail schema."""

    provider_code: Optional[str] = None
    provider_message: Optional[str] = None


class ErrorResponse(BaseModel):
    """Standard error response."""

    error: dict[str, Any] = Field(
        ...,
        examples=[
            {
                "code": "PAYMENT_FAILED",
                "message": "Payment was declined by the bank",
                "details": {
                    "provider_code": "BAD_REQUEST_ERROR",
                    "provider_message": "Card declined",
                },
            }
        ],
    )
    request_id: str


class PaginatedResponse(BaseModel, Generic[T]):
    """Paginated response wrapper."""

    items: list[T]
    total: int
    limit: int
    offset: int


class CustomerInfo(BaseSchema):
    """Customer information for payments."""

    email: Optional[str] = Field(None, max_length=255)
    phone: Optional[str] = Field(None, max_length=20)


class TimestampMixin(BaseSchema):
    """Mixin for timestamp fields."""

    created_at: datetime
    updated_at: Optional[datetime] = None
