import json
from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.dialects.postgresql import insert

from app.adapters import get_adapter_class
from app.models import Payment, WebhookEvent
from app.models.enums import Provider
from app.services.payment_orchestrator import PaymentOrchestrator
from app.services.tenant_service import TenantService
from app.utils.exceptions import NotFoundError, UnauthorizedError


class WebhookService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.tenants = TenantService(db)
        self.payments = PaymentOrchestrator(db)

    async def process_webhook(
        self, tenant_id: str, provider: Provider, payload_bytes: bytes, signature: str | None
    ) -> dict:
        credentials = await self.tenants.get_provider_credentials(tenant_id, provider)
        adapter = get_adapter_class(provider)(credentials)
        if not adapter.verify_webhook_signature(payload_bytes, signature or ""):
            raise UnauthorizedError("Invalid webhook signature")
        payload = json.loads(payload_bytes.decode("utf-8"))
        event_id, event_type, provider_payment_id, event_data = adapter.parse_webhook_event(payload)
        insert_stmt = (
            insert(WebhookEvent)
            .values(
                tenant_id=tenant_id,
                provider=provider,
                provider_event_id=event_id,
                event_type=event_type,
                payload=payload,
                processed=False,
            )
            .on_conflict_do_nothing(index_elements=["provider", "provider_event_id"])
            .returning(WebhookEvent.id)
        )
        event_row_id = (await self.db.execute(insert_stmt)).scalar_one_or_none()
        event = None
        if event_row_id is None:
            result = await self.db.execute(
                select(WebhookEvent)
                .where(WebhookEvent.provider == provider, WebhookEvent.provider_event_id == event_id)
                .with_for_update()
            )
            event = result.scalar_one()
        if event and event.processed:
            return {"status": "duplicate", "event_id": event_id}

        result = await self.db.execute(
            select(Payment).where(
                Payment.tenant_id == tenant_id, Payment.provider_ref == provider_payment_id
            ).with_for_update()
        )
        payment = result.scalar_one_or_none()
        if not payment:
            raise NotFoundError("Webhook payment not found")

        provider_status = (
            event_data.get("status")
            or event_data.get("payment_status")
            or event_data.get("STATUS")
            or event_data.get("resultStatus")
            or ""
        )
        await self.payments.mark_webhook_verified(payment, provider_status, payload)
        if event_row_id is not None:
            await self.db.execute(
                update(WebhookEvent)
                .where(WebhookEvent.id == event_row_id)
                .values(payment_id=payment.id, processed=True, processed_at=datetime.now(timezone.utc))
            )
        else:
            event.payment_id = payment.id
            event.processed = True
            event.processed_at = datetime.now(timezone.utc)
        await self.db.commit()
        return {"status": "processed", "event_id": event_id, "payment_id": payment.id}
