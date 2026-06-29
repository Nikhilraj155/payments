from datetime import datetime

from pydantic import Field

from app.models.enums import PaymentStatus
from app.schemas.common import BaseSchema


class ReconciliationLogResponse(BaseSchema):
    id: str
    payment_id: str
    old_status: PaymentStatus
    new_status: PaymentStatus
    provider_status: str | None = None
    fixed_at: datetime
    run_date: datetime
    error: str | None = None


class ListReconciliationLogsParams(BaseSchema):
    status: PaymentStatus | None = None
    from_date: datetime | None = Field(None, alias="from")
    to_date: datetime | None = Field(None, alias="to")
    limit: int = Field(50, ge=1, le=100)
    offset: int = Field(0, ge=0)
