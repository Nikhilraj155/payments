from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, UUIDMixin


class ReconciliationLog(Base, UUIDMixin):
    """Log of reconciliation job fixes and provider errors."""

    __tablename__ = "reconciliation_logs"

    run_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    payment_id: Mapped[str] = mapped_column(UUID(as_uuid=False), nullable=False, index=True)
    old_status: Mapped[str] = mapped_column(String(50), nullable=False)
    new_status: Mapped[str] = mapped_column(String(50), nullable=False)
    provider_status: Mapped[Optional[str]] = mapped_column(String(100))
    fixed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    error: Mapped[Optional[str]] = mapped_column(Text)
