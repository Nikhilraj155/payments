from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import PaymentStatus, Provider
from app.schemas.common import BaseSchema, CustomerInfo


class CustomerDetails(BaseModel):
    email: Optional[str] = None
    phone: Optional[str] = None


class CreatePaymentRequest(BaseModel):
    """Request to create a new payment."""

    amount: int = Field(..., gt=0, le=100_000_000_00, description="Amount in smallest unit (paise)")
    currency: str = Field("INR", max_length=3)
    provider: Optional[Provider] = Field(None, description="Provider to use (optional)")
    customer: Optional[CustomerInfo] = None
    metadata: Optional[dict[str, Any]] = None
    return_url: str = Field(..., max_length=2000)
    webhook_url: Optional[str] = Field(None, max_length=2000)


class PaymentCreate(BaseModel):
    amount: int = Field(gt=0, le=100_000_000_00, description="Amount in the smallest currency unit")
    currency: str = Field(default="INR", min_length=3, max_length=3)
    provider: Provider
    payment_method: Optional[str] = None
    customer: CustomerDetails = Field(default_factory=CustomerDetails)
    metadata: dict[str, Any] = Field(default_factory=dict)
    return_url: str = Field(..., max_length=2000)
    webhook_url: Optional[str] = None


class VerifyPaymentRequest(BaseModel):
    """Request to verify payment after redirect."""

    provider_data: dict[str, Any] = Field(
        ...,
        description="Provider-specific verification data",
        examples=[
            {
                "razorpay_payment_id": "pay_xyz",
                "razorpay_order_id": "order_xyz",
                "razorpay_signature": "sig_xyz",
            }
        ],
    )


class PaymentVerify(BaseModel):
    provider_payment_id: str
    provider_order_id: Optional[str] = None
    signature: Optional[str] = None
    extra: dict[str, Any] = Field(default_factory=dict)


class PaymentResponse(BaseSchema):
    """Payment response."""

    id: str
    status: PaymentStatus
    amount: int
    currency: str
    provider: Provider
    provider_ref: Optional[str] = None
    checkout_url: Optional[str] = None
    checkout_data: Optional[dict[str, Any]] = None
    return_url: Optional[str] = None
    expires_at: Optional[datetime] = None
    created_at: datetime


class PaymentDetailResponse(PaymentResponse):
    """Detailed payment response."""

    payment_method: Optional[str] = None
    customer_email: Optional[str] = None
    customer_phone: Optional[str] = None
    metadata: Optional[dict[str, Any]] = None
    api_verified: bool = False
    webhook_verified: bool = False
    total_refunded: int = 0
    completed_at: Optional[datetime] = None
    updated_at: datetime


class CancelPaymentRequest(BaseModel):
    """Request to cancel a payment."""

    reason: Optional[str] = Field(None, max_length=255)
    refund_if_paid: bool = Field(
        False,
        description="If payment is already completed, trigger a refund",
    )


class ListPaymentsParams(BaseModel):
    """Query parameters for listing payments."""

    status: Optional[PaymentStatus] = None
    from_date: Optional[datetime] = Field(None, alias="from")
    to_date: Optional[datetime] = Field(None, alias="to")
    limit: int = Field(50, ge=1, le=100)
    offset: int = Field(0, ge=0)

