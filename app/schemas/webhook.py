from typing import Any

from pydantic import BaseModel


class WebhookPayload(BaseModel):
    event_id: str
    event_type: str
    payment_id: str | None = None
    provider_payment_id: str | None = None
    status: str | None = None
    raw: dict[str, Any]
