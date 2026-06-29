from datetime import datetime
from typing import Optional, TYPE_CHECKING

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, String, func
from sqlalchemy.types import TypeDecorator
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, UUIDMixin
from app.models.enums import Environment

if TYPE_CHECKING:
    from app.models.tenant import Tenant


class EnvironmentType(TypeDecorator):
    """Store enum as text while accepting legacy uppercase rows."""

    impl = String(20)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if isinstance(value, Environment):
            return value.value.upper()
        return str(value).upper()

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return Environment(str(value).lower())


class APIKey(Base, UUIDMixin):
    """API key model for tenant and admin authentication."""

    __tablename__ = "api_keys"
    __table_args__ = (
        CheckConstraint(
            "(is_admin = false) OR (is_admin = true AND tenant_id IS NULL)",
            name="chk_admin_key_no_tenant",
        ),
        CheckConstraint(
            "(is_admin = true) OR (is_admin = false AND tenant_id IS NOT NULL)",
            name="chk_tenant_key_has_tenant",
        ),
    )

    tenant_id: Mapped[Optional[str]] = mapped_column(
        UUID(as_uuid=False), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=True, index=True
    )
    key_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    key_prefix: Mapped[str] = mapped_column(String(20), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    environment: Mapped[Environment] = mapped_column(EnvironmentType(), nullable=False)
    scopes: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    last_used_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    revoked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    tenant: Mapped[Optional["Tenant"]] = relationship("Tenant", back_populates="api_keys")
