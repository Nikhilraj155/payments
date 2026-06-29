import asyncio
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.jobs.celery_app import celery_app
from app.models.enums import PaymentStatus


def _make_session_maker() -> async_sessionmaker[AsyncSession]:
    """Create a fresh async engine + session maker per task invocation.

    Celery prefork workers run in forked processes. The module-level engine
    from app.database is bound to the parent process's event loop and cannot
    be reused inside asyncio.run(). A fresh engine avoids the
    'Future attached to a different loop' error.
    """
    from app.config import get_settings
    from app.utils.database_url import asyncpg_engine_args

    settings = get_settings()
    url, connect_args = asyncpg_engine_args(settings.database_url)
    engine = create_async_engine(url, pool_pre_ping=True, connect_args=connect_args)
    return async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


def _map_provider_status(provider_status: str) -> PaymentStatus | None:
    status = provider_status.lower()
    if status in {"captured", "paid", "succeeded", "txn_success"}:
        return PaymentStatus.COMPLETED
    if status in {"failed", "txn_failure"}:
        return PaymentStatus.FAILED
    if status in {"expired"}:
        return PaymentStatus.EXPIRED
    return None


@celery_app.task(name="app.jobs.tasks.reconciliation_job")
def reconciliation_job():
    """Verify stuck payments with providers and log status fixes."""

    async def _run():
        from app.adapters import get_adapter_class
        from app.models import Payment, ProviderConfig, ReconciliationLog
        from app.utils.encryption import decrypt_credentials

        session_maker = _make_session_maker()
        results = {"total_checked": 0, "mismatches_found": 0, "mismatches_fixed": 0, "errors": 0}
        async with session_maker() as db:
            cutoff = datetime.now(timezone.utc) - timedelta(minutes=30)
            result = await db.execute(
                select(Payment).where(
                    Payment.status.in_(
                        [PaymentStatus.PENDING, PaymentStatus.PROCESSING, PaymentStatus.ATTEMPTED]
                    ),
                    Payment.created_at < cutoff,
                )
            )
            stuck_payments = result.scalars().all()
            results["total_checked"] = len(stuck_payments)

            for payment in stuck_payments:
                try:
                    # Lock the row to prevent races with concurrent webhooks
                    locked_result = await db.execute(
                        select(Payment).where(Payment.id == payment.id).with_for_update()
                    )
                    payment = locked_result.scalar_one_or_none()
                    if not payment:
                        continue
                    # Re-check status after locking — a webhook may have already updated it
                    if payment.status not in {
                        PaymentStatus.PENDING,
                        PaymentStatus.PROCESSING,
                        PaymentStatus.ATTEMPTED,
                    }:
                        await db.commit()
                        continue

                    config_result = await db.execute(
                        select(ProviderConfig).where(
                            ProviderConfig.tenant_id == payment.tenant_id,
                            ProviderConfig.provider == payment.provider,
                        )
                    )
                    config = config_result.scalar_one_or_none()
                    if not config:
                        await db.commit()
                        continue
                    adapter = get_adapter_class(payment.provider)(decrypt_credentials(config.credentials))
                    provider_status = await adapter.get_payment_status(payment.provider_ref or payment.id)
                    new_status = _map_provider_status(provider_status)
                    if new_status and new_status != payment.status:
                        old_status = payment.status
                        payment.status = new_status
                        if new_status == PaymentStatus.COMPLETED:
                            payment.completed_at = datetime.now(timezone.utc)
                        db.add(
                            ReconciliationLog(
                                run_date=datetime.now(timezone.utc),
                                payment_id=payment.id,
                                old_status=old_status.value,
                                new_status=new_status.value,
                                provider_status=provider_status,
                                fixed_at=datetime.now(timezone.utc),
                            )
                        )
                        results["mismatches_found"] += 1
                        results["mismatches_fixed"] += 1
                    # Commit per-payment so a later failure doesn't roll back earlier fixes
                    await db.commit()
                except Exception as exc:
                    await db.rollback()
                    results["errors"] += 1
                    try:
                        db.add(
                            ReconciliationLog(
                                run_date=datetime.now(timezone.utc),
                                payment_id=payment.id,
                                old_status=payment.status.value,
                                new_status=payment.status.value,
                                fixed_at=datetime.now(timezone.utc),
                                error=str(exc),
                            )
                        )
                        await db.commit()
                    except Exception:
                        await db.rollback()
        return results

    return asyncio.run(_run())


@celery_app.task(name="app.jobs.tasks.webhook_delivery_job")
def webhook_delivery_job():
    """Deliver pending client webhooks with retry tracking."""

    async def _run():
        from app.services.webhook_delivery_service import WebhookDeliveryService

        session_maker = _make_session_maker()
        async with session_maker() as db:
            return await WebhookDeliveryService(db).deliver_pending()

    return asyncio.run(_run())


@celery_app.task(name="app.jobs.tasks.key_expiry_job")
def key_expiry_job():
    """Deactivate expired API keys."""

    async def _run():
        from app.models import APIKey

        session_maker = _make_session_maker()
        async with session_maker() as db:
            result = await db.execute(
                select(APIKey).where(
                    APIKey.expires_at.is_not(None),
                    APIKey.expires_at <= datetime.now(timezone.utc),
                    APIKey.is_active.is_(True),
                )
            )
            keys = result.scalars().all()
            for key in keys:
                key.is_active = False
                key.revoked_at = datetime.now(timezone.utc)
            await db.commit()
            return {"expired": len(keys)}

    return asyncio.run(_run())


@celery_app.task(name="app.jobs.tasks.idempotency_cleanup_job")
def idempotency_cleanup_job():
    """Delete expired idempotency keys."""

    async def _run():
        from app.models import IdempotencyKey

        session_maker = _make_session_maker()
        async with session_maker() as db:
            result = await db.execute(
                delete(IdempotencyKey).where(
                    IdempotencyKey.expires_at <= datetime.now(timezone.utc),
                )
            )
            await db.commit()
            return {"deleted": result.rowcount}

    return asyncio.run(_run())


@celery_app.task(name="app.jobs.tasks.request_log_cleanup_job")
def request_log_cleanup_job():
    """Delete request logs older than retention period."""

    async def _run():
        from app.config import get_settings
        from app.models import RequestLog

        settings = get_settings()
        cutoff = datetime.now(timezone.utc) - timedelta(days=settings.request_log_retention_days)
        session_maker = _make_session_maker()
        async with session_maker() as db:
            result = await db.execute(
                delete(RequestLog).where(RequestLog.timestamp < cutoff)
            )
            await db.commit()
            return {"deleted": result.rowcount}

    return asyncio.run(_run())
