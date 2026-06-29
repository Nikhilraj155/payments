from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Payment, ReconciliationLog
from app.models.enums import PaymentStatus


class ReconciliationService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def list_tenant_reconciliation_logs(
        self,
        tenant_id: str,
        *,
        status: PaymentStatus | None = None,
        from_date: datetime | None = None,
        to_date: datetime | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ReconciliationLog]:
        query = (
            select(ReconciliationLog)
            .join(Payment, Payment.id == ReconciliationLog.payment_id)
            .where(Payment.tenant_id == tenant_id)
        )
        if status is not None:
            query = query.where(ReconciliationLog.new_status == status.value)
        if from_date is not None:
            query = query.where(ReconciliationLog.fixed_at >= from_date)
        if to_date is not None:
            query = query.where(ReconciliationLog.fixed_at <= to_date)
        result = await self.db.execute(
            query.order_by(ReconciliationLog.fixed_at.desc()).limit(limit).offset(offset)
        )
        return result.scalars().all()
