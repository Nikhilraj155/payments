from datetime import datetime
from typing import Optional, TYPE_CHECKING

from sqlalchemy import BigInteger, Boolean, DateTime, Enum, ForeignKey, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDMixin
from app.models.enums import PaymentStatus, Provider

if TYPE_CHECKING:
    from app.models.refund import Refund


class Payment(Base, UUIDMixin, TimestampMixin):
    """Payment record with double-verification flags."""

    __tablename__ = "payments"
    __table_args__ = (UniqueConstraint("tenant_id", "idempotency_key", name="uq_payment_idempotency"),)

    tenant_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    request_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    provider: Mapped[Provider] = mapped_column(
        Enum(Provider, native_enum=False, values_callable=lambda enum_cls: [item.value for item in enum_cls]),
        nullable=False,
    )
    provider_ref: Mapped[Optional[str]] = mapped_column(String(255), index=True)
    amount: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    status: Mapped[PaymentStatus] = mapped_column(
        Enum(
            PaymentStatus,
            native_enum=False,
            values_callable=lambda enum_cls: [item.value for item in enum_cls],
        ),
        nullable=False,
        default=PaymentStatus.CREATED,
    )
    payment_method: Mapped[Optional[str]] = mapped_column(String(50))
    customer_email: Mapped[Optional[str]] = mapped_column(String(255))
    customer_phone: Mapped[Optional[str]] = mapped_column(String(20))
    provider_metadata: Mapped[Optional[dict]] = mapped_column("metadata", JSONB, nullable=True)
    checkout_url: Mapped[Optional[str]] = mapped_column(Text)
    return_url: Mapped[Optional[str]] = mapped_column(Text)
    webhook_url: Mapped[Optional[str]] = mapped_column(Text)
    api_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    webhook_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    total_refunded: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    @property
    def checkout_data(self) -> Optional[dict]:
        if not self.provider_metadata:
            return None
        return self.provider_metadata.get("_checkout")

    refunds: Mapped[list["Refund"]] = relationship("Refund", back_populates="payment")
    events: Mapped[list["PaymentEvent"]] = relationship(
        "PaymentEvent", back_populates="payment", cascade="all, delete-orphan"
    )


class PaymentEvent(Base, UUIDMixin):
    """Payment event audit trail."""

    __tablename__ = "payment_events"

    payment_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("payments.id", ondelete="CASCADE"), nullable=False, index=True
    )
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)
    old_status: Mapped[Optional[str]] = mapped_column(String(50))
    new_status: Mapped[Optional[str]] = mapped_column(String(50))
    provider_data: Mapped[Optional[dict]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    payment: Mapped[Payment] = relationship("Payment", back_populates="events")
