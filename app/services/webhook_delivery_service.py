import asyncio
import ipaddress
import socket
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Payment, WebhookDeliveryLog
from app.models.enums import WebhookDeliveryStatus

# Backoff schedule in seconds: 1m, 5m, 15m, 30m, 1h
BACKOFF_SECONDS = [60, 300, 900, 1800, 3600]


def _next_backoff(attempt: int) -> timedelta:
    index = min(attempt, len(BACKOFF_SECONDS) - 1)
    return timedelta(seconds=BACKOFF_SECONDS[index])


class WebhookDeliveryService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def enqueue_payment_webhook(self, payment: Payment) -> None:
        if not payment.webhook_url:
            return
        await self._validate_webhook_url(payment.webhook_url)
        self.db.add(
            WebhookDeliveryLog(
                payment_id=payment.id,
                url=payment.webhook_url,
                attempt=0,
                next_attempt_at=datetime.now(timezone.utc),
            )
        )

    async def deliver_pending(self, max_attempts: int = 5) -> dict:
        now = datetime.now(timezone.utc)
        result = await self.db.execute(
            select(WebhookDeliveryLog).where(
                WebhookDeliveryLog.status.in_(
                    [WebhookDeliveryStatus.PENDING, WebhookDeliveryStatus.FAILED]
                ),
                WebhookDeliveryLog.attempt < max_attempts,
                # Only pick up logs whose backoff window has elapsed
                (WebhookDeliveryLog.next_attempt_at.is_(None))
                | (WebhookDeliveryLog.next_attempt_at <= now),
            )
        )
        logs = result.scalars().all()
        delivered = 0
        failed = 0
        async with httpx.AsyncClient(timeout=10.0) as client:
            for log in logs:
                payment = await self.db.get(Payment, log.payment_id)
                if not payment:
                    log.status = WebhookDeliveryStatus.EXHAUSTED
                    failed += 1
                    continue
                try:
                    await self._validate_webhook_url(log.url)
                    response = await client.post(
                        log.url,
                        json={
                            "payment_id": payment.id,
                            "status": payment.status.value,
                            "provider": payment.provider.value,
                            "provider_ref": payment.provider_ref,
                            "amount": payment.amount,
                            "currency": payment.currency,
                        },
                    )
                    log.response_code = response.status_code
                    if 200 <= response.status_code < 300:
                        log.status = WebhookDeliveryStatus.DELIVERED
                        log.next_attempt_at = None
                        delivered += 1
                    else:
                        log.status = WebhookDeliveryStatus.FAILED
                        log.error = response.text[:1000]
                        failed += 1
                except Exception as exc:
                    log.status = WebhookDeliveryStatus.FAILED
                    log.error = str(exc)[:1000]
                    failed += 1
                finally:
                    log.attempt += 1
                    if log.status == WebhookDeliveryStatus.DELIVERED:
                        pass  # already handled above
                    elif log.attempt >= max_attempts:
                        log.status = WebhookDeliveryStatus.EXHAUSTED
                        log.next_attempt_at = None
                    else:
                        log.next_attempt_at = now + _next_backoff(log.attempt)
        await self.db.commit()
        return {"checked": len(logs), "delivered": delivered, "failed": failed}

    @staticmethod
    async def _validate_webhook_url(url: str) -> None:
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("webhook_url must use http or https and include a hostname")
        host = parsed.hostname.lower()
        if host == "localhost":
            raise ValueError("webhook_url localhost is not allowed")
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        try:
            address = ipaddress.ip_address(host)
            WebhookDeliveryService._validate_public_address(address)
            return
        except ValueError:
            pass

        resolved = await asyncio.to_thread(socket.getaddrinfo, host, port, type=socket.SOCK_STREAM)
        if not resolved:
            raise ValueError("webhook_url hostname could not be resolved")
        for _, _, _, _, sockaddr in resolved:
            WebhookDeliveryService._validate_public_address(ipaddress.ip_address(sockaddr[0]))

    @staticmethod
    def _validate_public_address(address: ipaddress._BaseAddress) -> None:
        if (
            address.is_private
            or address.is_loopback
            or address.is_link_local
            or address.is_reserved
            or address.is_unspecified
            or address.is_multicast
        ):
            raise ValueError("webhook_url must not target private or loopback addresses")
