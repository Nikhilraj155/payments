from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import RefundStatus
from app.schemas.common import BaseSchema


class CreateRefundRequest(BaseModel):
    """Request to create a refund."""

    amount: Optional[int] = Field(
        None,
        gt=0,
        description="Refund amount in smallest unit. If not provided, full refund.",
    )
    reason: Optional[str] = Field(None, max_length=255)


class RefundCreate(BaseModel):
    amount: Optional[int] = Field(default=None, gt=0)
    reason: Optional[str] = None

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return value
        stripped = value.strip()
        if not stripped:
            raise ValueError("Refund reason must not be empty")
        return stripped


class RefundResponse(BaseSchema):
    """Refund response."""

    id: str
    payment_id: str
    amount: int
    reason: Optional[str] = None
    status: RefundStatus
    provider_ref: Optional[str] = None
    failure_reason: Optional[str] = None
    initiated_by: Optional[str] = None
    created_at: datetime
    updated_at: datetime

