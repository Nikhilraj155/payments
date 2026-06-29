import json
from datetime import datetime, timezone
from uuid import uuid4
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.adapters import get_adapter_class
from app.adapters.base import PaymentRequest, VerificationRequest
from app.models import Payment, PaymentEvent
from app.models.enums import PaymentStatus
from app.schemas.payment import CancelPaymentRequest, PaymentCreate, PaymentVerify
from app.schemas.refund import RefundCreate
from app.services.idempotency_service import IdempotencyService
from app.services.tenant_service import TenantService
from app.services.webhook_delivery_service import WebhookDeliveryService
from app.utils.circuit_breaker import provider_circuit_breaker
from app.utils.exceptions import ConflictError, NotFoundError
from app.utils.security import stable_hash


class PaymentOrchestrator:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.tenants = TenantService(db)
        self.idempotency = IdempotencyService(db)

    async def create_payment(
        self,
        tenant_id: str,
        data: PaymentCreate,
        idempotency_key: str | None,
        public_base_url: str | None = None,
    ) -> Payment:
        request_hash = stable_hash(data.model_dump_json())
        claim_id: str | None = None
        if idempotency_key:
            claim_id, existing_payment = await self.idempotency.claim_payment_key(
                tenant_id, idempotency_key, request_hash
            )
            if existing_payment:
                return existing_payment
            if claim_id:
                await self.db.commit()
        else:
            claim_id = None

        payment_id = str(uuid4())
        try:
            credentials = await self.tenants.get_provider_credentials(tenant_id, data.provider)
            adapter = get_adapter_class(data.provider)(credentials)
            payment_request = PaymentRequest(
                    amount=data.amount,
                    currency=data.currency,
                    customer_email=data.customer.email,
                    customer_phone=data.customer.phone,
                    return_url=data.return_url,
                    webhook_url=data.webhook_url,
                    metadata=data.metadata,
                    payment_id=payment_id,
                    public_base_url=public_base_url,
                )
            provider_payment = await provider_circuit_breaker.call(
                data.provider.value,
                lambda: adapter.create_payment(payment_request),
            )
        except Exception:
            await self.db.rollback()
            if claim_id:
                await self.idempotency.release_payment_key(claim_id)
                await self.db.commit()
            raise
        payment = Payment(
            id=payment_id,
            tenant_id=tenant_id,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
            provider=data.provider,
            provider_ref=provider_payment.provider_ref,
            amount=data.amount,
            currency=data.currency,
            status=PaymentStatus.PENDING,
            payment_method=data.payment_method,
            customer_email=data.customer.email,
            customer_phone=data.customer.phone,
            provider_metadata={
                **data.metadata,
                "_checkout": provider_payment.raw_response.get("checkout_data"),
                "_provider_response": provider_payment.raw_response,
            },
            checkout_url=provider_payment.checkout_url,
            return_url=data.return_url,
            webhook_url=data.webhook_url,
        )
        try:
            self.db.add(payment)
            await self.db.flush()
            self.db.add(PaymentEvent(payment_id=payment.id, event_type="created", new_status=payment.status.value))
            if claim_id:
                await self.idempotency.save_payment_key(
                    claim_id,
                    payment,
                    {
                        "payment_id": payment.id,
                        "provider_ref": payment.provider_ref,
                        "status": payment.status.value,
                        "checkout_url": payment.checkout_url,
                        "created_at": payment.created_at.isoformat() if payment.created_at else None,
                    },
                )
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise
        await self.db.refresh(payment)
        return payment

    async def cancel_payment(
        self,
        tenant_id: str,
        payment_id: str,
        data: CancelPaymentRequest,
        idempotency_key: str | None = None,
    ) -> Payment:
        payment = await self.get_payment(tenant_id, payment_id, for_update=True)

        if payment.status == PaymentStatus.CANCELLED:
            return payment

        if payment.status in {PaymentStatus.COMPLETED, PaymentStatus.PARTIALLY_REFUNDED}:
            if not data.refund_if_paid:
                raise ConflictError("Cannot cancel a completed payment without refund_if_paid=true")

            remaining_amount = payment.amount - payment.total_refunded
            if remaining_amount <= 0:
                raise ConflictError("Payment is already fully refunded")

            from app.services.refund_service import RefundService

            await RefundService(self.db).create_refund(
                tenant_id,
                payment_id,
                RefundCreate(amount=remaining_amount, reason=data.reason),
                idempotency_key,
            )
            payment = await self.get_payment(tenant_id, payment_id)
            return payment

        if payment.status in {PaymentStatus.PENDING, PaymentStatus.PROCESSING}:
            old_status = payment.status
            payment.status = PaymentStatus.CANCELLED
            self.db.add(
                PaymentEvent(
                    payment_id=payment.id,
                    event_type="cancelled",
                    old_status=old_status.value,
                    new_status=payment.status.value,
                    provider_data={"reason": data.reason},
                )
            )
            await self.db.commit()
            await self.db.refresh(payment)
            return payment

        raise ConflictError("Cannot cancel payment in its current state")

    async def get_payment(self, tenant_id: str, payment_id: str, *, for_update: bool = False) -> Payment:
        if for_update:
            result = await self.db.execute(
                select(Payment).where(Payment.id == payment_id).with_for_update()
            )
            payment = result.scalar_one_or_none()
        else:
            payment = await self.db.get(Payment, payment_id)
        if not payment or payment.tenant_id != tenant_id:
            raise NotFoundError("Payment not found")
        return payment

    async def list_tenant_payments(
        self,
        tenant_id: str,
        statuses: Sequence[PaymentStatus],
    ) -> list[Payment]:
        result = await self.db.execute(
            select(Payment)
            .where(
                Payment.tenant_id == tenant_id,
                Payment.status.in_(list(statuses)),
            )
            .order_by(Payment.created_at.desc())
        )
        payments = result.scalars().all()
        return [payment for payment in payments if payment.tenant_id == tenant_id and payment.status in statuses]

    async def list_all_tenant_payments(
        self,
        tenant_id: str,
        *,
        status: PaymentStatus | None = None,
        from_date: datetime | None = None,
        to_date: datetime | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Payment]:
        query = select(Payment).where(Payment.tenant_id == tenant_id)
        if status is not None:
            query = query.where(Payment.status == status)
        if from_date is not None:
            query = query.where(Payment.created_at >= from_date)
        if to_date is not None:
            query = query.where(Payment.created_at <= to_date)
        result = await self.db.execute(
            query.order_by(Payment.created_at.desc()).limit(limit).offset(offset)
        )
        payments = result.scalars().all()
        return [payment for payment in payments if payment.tenant_id == tenant_id]

    async def verify_payment(self, tenant_id: str, payment_id: str, data: PaymentVerify) -> Payment:
        payment = await self.get_payment(tenant_id, payment_id, for_update=True)
        credentials = await self.tenants.get_provider_credentials(tenant_id, payment.provider)
        adapter = get_adapter_class(payment.provider)(credentials)
        provider_data = data.model_dump()
        if payment.provider.value == "razorpay":
            provider_data.update(
                {
                    "razorpay_payment_id": data.provider_payment_id,
                    "razorpay_order_id": data.provider_order_id,
                    "razorpay_signature": data.signature,
                }
            )
            # Forward all razorpay_* fields the redirect carried (payment_link_id,
            # payment_link_status, payment_link_reference_id, etc.) so the adapter
            # can pick the correct signature scheme.
            for k, v in (data.extra or {}).items():
                if k.startswith("razorpay_"):
                    provider_data[k] = v
        verification_request = VerificationRequest(
            payment_id=payment.id,
            provider_ref=payment.provider_ref or "",
            provider_data=provider_data,
        )
        is_valid = await adapter.verify_payment(verification_request)
        old_status = payment.status
        payment.api_verified = is_valid
        if not is_valid:
            if payment.status != PaymentStatus.FAILED:
                payment.status = PaymentStatus.FAILED
                await WebhookDeliveryService(self.db).enqueue_payment_webhook(payment)
        elif payment.status != PaymentStatus.COMPLETED:
            # Redirect signature is authoritative — mark complete and notify merchant
            # even if the async webhook hasn't arrived yet.
            payment.status = PaymentStatus.COMPLETED
            payment.completed_at = datetime.now(timezone.utc)
            await WebhookDeliveryService(self.db).enqueue_payment_webhook(payment)
        self.db.add(
            PaymentEvent(
                payment_id=payment.id,
                event_type="api_verified",
                old_status=old_status.value,
                new_status=payment.status.value,
                provider_data=json.loads(data.model_dump_json()),
            )
        )
        await self.db.commit()
        await self.db.refresh(payment)
        return payment

    async def mark_webhook_verified(self, payment: Payment, provider_status: str, raw: dict) -> Payment:
        old_status = payment.status
        payment.webhook_verified = provider_status.lower() in {"captured", "paid", "txn_success", "succeeded"}
        # Webhook is the source of truth — terminal states fire outbound delivery
        # regardless of api_verified, since the browser redirect is best-effort.
        if payment.webhook_verified and payment.status != PaymentStatus.COMPLETED:
            payment.status = PaymentStatus.COMPLETED
            payment.completed_at = datetime.now(timezone.utc)
            await WebhookDeliveryService(self.db).enqueue_payment_webhook(payment)
        elif provider_status.lower() in {"failed", "txn_failure", "expired"} and payment.status != PaymentStatus.FAILED:
            payment.status = PaymentStatus.FAILED
            await WebhookDeliveryService(self.db).enqueue_payment_webhook(payment)
        self.db.add(
            PaymentEvent(
                payment_id=payment.id,
                event_type="webhook_verified",
                old_status=old_status.value,
                new_status=payment.status.value,
                provider_data=raw,
            )
        )
        return payment
