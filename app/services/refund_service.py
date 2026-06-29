from sqlalchemy.ext.asyncio import AsyncSession

from app.adapters import get_adapter_class
from app.adapters.base import RefundRequest
from app.models import Refund
from app.models.enums import PaymentStatus, RefundStatus
from app.schemas.refund import RefundCreate
from app.services.idempotency_service import IdempotencyService
from app.services.payment_orchestrator import PaymentOrchestrator
from app.services.tenant_service import TenantService
from app.utils.circuit_breaker import provider_circuit_breaker
from app.utils.exceptions import ConflictError, InvalidRequestError
from app.utils.security import stable_hash


class RefundService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.payments = PaymentOrchestrator(db)
        self.tenants = TenantService(db)
        self.idempotency = IdempotencyService(db)

    async def create_refund(
        self, tenant_id: str, payment_id: str, data: RefundCreate, idempotency_key: str | None
    ) -> Refund:
        payment = await self.payments.get_payment(tenant_id, payment_id, for_update=True)
        if payment.status not in {PaymentStatus.COMPLETED, PaymentStatus.PARTIALLY_REFUNDED}:
            raise ConflictError("Only completed payments can be refunded")

        amount = data.amount or (payment.amount - payment.total_refunded)
        if amount <= 0 or payment.total_refunded + amount > payment.amount:
            raise ConflictError("Refund amount exceeds refundable balance")

        if not payment.provider_ref:
            raise InvalidRequestError("Payment has no provider reference — cannot issue refund")

        # Idempotency: claim-before-call pattern (same as payments)
        claim_id: str | None = None
        if idempotency_key:
            request_hash = stable_hash(f"{payment_id}:{amount}:{data.reason}")
            claim_id, existing_refund = await self.idempotency.claim_refund_key(
                tenant_id, idempotency_key, request_hash
            )
            if existing_refund:
                return existing_refund
            if claim_id:
                await self.db.commit()
        else:
            claim_id = None

        try:
            credentials = await self.tenants.get_provider_credentials(tenant_id, payment.provider)
            adapter = get_adapter_class(payment.provider)(credentials)
            refund_request = RefundRequest(
                provider_payment_ref=payment.provider_ref,
                amount=amount,
                reason=data.reason,
            )
            provider_refund = await provider_circuit_breaker.call(
                payment.provider.value,
                lambda: adapter.refund_payment(refund_request),
            )
        except Exception:
            await self.db.rollback()
            if claim_id:
                await self.idempotency.release_payment_key(claim_id)
                await self.db.commit()
            raise

        refund = Refund(
            payment_id=payment.id,
            idempotency_key=idempotency_key,
            amount=amount,
            reason=data.reason,
            initiated_by="api",
            status=RefundStatus.COMPLETED
            if provider_refund.status.lower() in {"processed", "succeeded", "txn_success"}
            else RefundStatus.PROCESSING,
            provider_ref=provider_refund.provider_ref,
            provider_data=provider_refund.raw_response,
        )
        payment.total_refunded += amount
        payment.status = (
            PaymentStatus.REFUNDED
            if payment.total_refunded == payment.amount
            else PaymentStatus.PARTIALLY_REFUNDED
        )
        self.db.add(refund)
        if claim_id:
            await self.idempotency.save_refund_key(
                claim_id,
                refund,
                {
                    "refund_id": refund.id,
                    "payment_id": refund.payment_id,
                    "amount": refund.amount,
                    "status": refund.status.value,
                    "provider_ref": refund.provider_ref,
                    "created_at": refund.created_at.isoformat() if refund.created_at else None,
                },
            )
        await self.db.commit()
        await self.db.refresh(refund)
        return refund
