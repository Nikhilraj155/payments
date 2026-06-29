from datetime import datetime
from typing import Optional, TYPE_CHECKING

from sqlalchemy import BigInteger, DateTime, Enum, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, UUIDMixin
from app.models.enums import RefundStatus

if TYPE_CHECKING:
    from app.models.payment import Payment


class Refund(Base, UUIDMixin):
    """Refund record."""

    __tablename__ = "refunds"

    payment_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("payments.id", ondelete="CASCADE"), nullable=False, index=True
    )
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(255))
    amount: Mapped[int] = mapped_column(BigInteger, nullable=False)
    reason: Mapped[Optional[str]] = mapped_column(Text)
    status: Mapped[RefundStatus] = mapped_column(
        Enum(
            RefundStatus,
            native_enum=False,
            values_callable=lambda enum_cls: [item.value for item in enum_cls],
        ),
        nullable=False,
        default=RefundStatus.PENDING,
    )
    provider_ref: Mapped[Optional[str]] = mapped_column(String(255), index=True)
    failure_reason: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    initiated_by: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    provider_data: Mapped[Optional[dict]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    payment: Mapped["Payment"] = relationship("Payment", back_populates="refunds")
