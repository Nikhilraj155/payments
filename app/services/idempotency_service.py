from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.dialects.postgresql import insert

from app.models import IdempotencyKey, Payment, Refund
from app.utils.exceptions import ConflictError

DEFAULT_IDEMPOTENCY_TTL_SECONDS = 24 * 60 * 60


class IdempotencyService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def claim_payment_key(
        self, tenant_id: str, key: str, request_hash: str
    ) -> tuple[str | None, Payment | None]:
        expires_at = datetime.now(timezone.utc) + timedelta(seconds=DEFAULT_IDEMPOTENCY_TTL_SECONDS)
        claim_id = str(uuid4())
        stmt = (
            insert(IdempotencyKey)
            .values(
                id=claim_id,
                tenant_id=tenant_id,
                key=key,
                response={"request_hash": request_hash, "state": "processing"},
                expires_at=expires_at,
            )
            .on_conflict_do_nothing(index_elements=["tenant_id", "key"])
            .returning(IdempotencyKey.id)
        )
        inserted = (await self.db.execute(stmt)).scalar_one_or_none()
        await self.db.flush()
        if inserted:
            return inserted, None

        existing_key = await self._get_key_for_update(tenant_id, key)
        existing_response = existing_key.response or {}
        if existing_response.get("request_hash") != request_hash:
            raise ConflictError("Same idempotency key used with a different payload")
        if existing_key.payment_id:
            payment = await self.db.get(Payment, existing_key.payment_id)
            return None, payment
        raise ConflictError("A request with this idempotency key is already being processed")

    async def get_payment_by_key(self, tenant_id: str, key: str) -> Payment | None:
        result = await self.db.execute(
            select(Payment).where(Payment.tenant_id == tenant_id, Payment.idempotency_key == key)
        )
        return result.scalar_one_or_none()

    async def get_refund_by_key(self, tenant_id: str, key: str) -> Refund | None:
        result = await self.db.execute(
            select(Refund)
            .join(Refund.payment)
            .where(Payment.tenant_id == tenant_id, Refund.idempotency_key == key)
        )
        return result.scalar_one_or_none()

    async def save_payment_key(self, claim_id: str, payment: Payment, response: dict[str, Any]) -> None:
        await self.db.execute(
            update(IdempotencyKey)
            .where(IdempotencyKey.id == claim_id)
            .values(
                payment_id=payment.id,
                response=response,
                expires_at=datetime.now(timezone.utc)
                + timedelta(seconds=DEFAULT_IDEMPOTENCY_TTL_SECONDS),
            )
        )

    async def release_payment_key(self, claim_id: str) -> None:
        await self.db.execute(
            delete(IdempotencyKey).where(IdempotencyKey.id == claim_id)
        )

    async def claim_refund_key(
        self, tenant_id: str, key: str, request_hash: str
    ) -> tuple[str | None, Refund | None]:
        expires_at = datetime.now(timezone.utc) + timedelta(seconds=DEFAULT_IDEMPOTENCY_TTL_SECONDS)
        claim_id = str(uuid4())
        stmt = (
            insert(IdempotencyKey)
            .values(
                id=claim_id,
                tenant_id=tenant_id,
                key=key,
                response={"request_hash": request_hash, "state": "processing"},
                expires_at=expires_at,
            )
            .on_conflict_do_nothing(index_elements=["tenant_id", "key"])
            .returning(IdempotencyKey.id)
        )
        inserted = (await self.db.execute(stmt)).scalar_one_or_none()
        await self.db.flush()
        if inserted:
            return inserted, None

        existing_key = await self._get_key_for_update(tenant_id, key)
        existing_response = existing_key.response or {}
        if existing_response.get("request_hash") != request_hash:
            raise ConflictError("Same idempotency key used with a different payload")
        if existing_response.get("state") == "processing":
            raise ConflictError("A request with this idempotency key is already being processed")
        # Key exists and is completed — find the refund
        refund_id = existing_response.get("refund_id")
        if refund_id:
            refund = await self.db.get(Refund, refund_id)
            return None, refund
        return None, None

    async def save_refund_key(self, claim_id: str, refund: Refund, response: dict[str, Any]) -> None:
        await self.db.execute(
            update(IdempotencyKey)
            .where(IdempotencyKey.id == claim_id)
            .values(
                response=response,
                expires_at=datetime.now(timezone.utc)
                + timedelta(seconds=DEFAULT_IDEMPOTENCY_TTL_SECONDS),
            )
        )

    @staticmethod
    def validate_idempotency_payload(
        existing: Any,
        amount: int,
        reason: str | None,
        *,
        payment_id: str | None = None,
        initiated_by: str | None = None,
        provider_data: dict[str, Any] | None = None,
    ) -> None:
        if (
            existing.amount != amount
            or existing.reason != reason
            or (payment_id is not None and getattr(existing, "payment_id", None) != payment_id)
            or (initiated_by is not None and getattr(existing, "initiated_by", None) != initiated_by)
            or (
                provider_data is not None
                and (getattr(existing, "provider_data", None) or {}) != provider_data
            )
        ):
            raise ConflictError("Same idempotency key used with a different request payload")

    async def _get_key_for_update(self, tenant_id: str, key: str) -> IdempotencyKey:
        result = await self.db.execute(
            select(IdempotencyKey)
            .where(IdempotencyKey.tenant_id == tenant_id, IdempotencyKey.key == key)
            .with_for_update()
        )
        existing = result.scalar_one()
        return existing
