from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import Environment, Provider
from app.schemas.common import BaseSchema


class CreateTenantRequest(BaseModel):
    """Request to create a tenant."""

    name: str = Field(..., max_length=255)
    slug: str = Field(..., max_length=100, pattern=r"^[a-z0-9-]+$")


class TenantCreate(BaseModel):
    name: str = Field(..., max_length=255)
    slug: str = Field(..., max_length=100, pattern=r"^[a-z0-9-]+$")


class TenantResponse(BaseSchema):
    """Tenant response."""

    id: str
    name: str
    slug: str
    is_active: bool
    created_at: datetime
    updated_at: datetime


class TenantCreatedResponse(TenantResponse):
    """Tenant creation response — includes the first API key (shown once)."""

    api_key: str = Field(description="First tenant API key (save securely — shown only once)")
    api_key_id: str
    api_key_prefix: str


class ConfigureProviderRequest(BaseModel):
    """Request to configure a provider for a tenant."""

    provider: Provider
    credentials: dict[str, str] = Field(
        ...,
        description="Provider-specific credentials",
        examples=[{"key_id": "rzp_live_xxx", "key_secret": "xxx"}],
    )
    is_default: bool = False



class ProviderConfigResponse(BaseSchema):
    """Provider configuration response."""

    id: str
    provider: Provider
    is_active: bool
    is_default: bool
    created_at: datetime


class TenantProviderPublicInfo(BaseModel):
    provider: Provider
    is_active: bool
    is_default: bool
    webhook_url: str


class TenantPublicInfoResponse(BaseModel):
    tenant_id: str
    org_id: str
    name: str
    slug: str
    is_active: bool
    provider_webhook_base_url: str
    providers: list[TenantProviderPublicInfo]


class CreateAPIKeyRequest(BaseModel):
    """Request to create an API key."""

    name: str = Field(..., max_length=100)
    environment: Environment
    scopes: list[str] = Field(
        ...,
        description="Permission scopes",
        examples=[["payments:create", "payments:read", "refunds:create"]],
    )
    expires_at: Optional[datetime] = None


class APIKeyCreate(BaseModel):
    name: str = Field(..., max_length=100)
    environment: Environment = Environment.TEST
    scopes: list[str] = Field(default_factory=lambda: ["payments:write", "refunds:write"])
    expires_at: Optional[datetime] = None


class APIKeyResponse(BaseSchema):
    """API key response (without the actual key)."""

    id: str
    key_prefix: str
    name: str
    environment: Environment
    scopes: list[str]
    is_active: bool
    last_used_at: Optional[datetime] = None
    expires_at: Optional[datetime] = None
    created_at: datetime


class APIKeyCreatedResponse(APIKeyResponse):
    """API key response with the actual key (only shown once)."""

    key: str


class UpdateAPIKeyRequest(BaseModel):
    """Request to update an API key."""

    is_active: Optional[bool] = None


class RotateAPIKeyRequest(BaseModel):
    """Request to rotate an API key."""

    revoke_old_after_hours: int = Field(24, ge=1, le=168)


class RotateAPIKeyResponse(BaseModel):
    """Response for API key rotation."""

    new_key: APIKeyCreatedResponse
    old_key: dict[str, Any]


class ReconciliationMismatch(BaseModel):
    payment_id: str
    old_status: str
    new_status: str
    provider_status: Optional[str] = None
    fixed_at: str


class ReconciliationError(BaseModel):
    payment_id: str
    error: str
    timestamp: str


class ReconciliationReportSummary(BaseModel):
    total_logs: int
    mismatches_found: int
    mismatches_fixed: int
    provider_api_errors: int


class ReconciliationReportResponse(BaseModel):
    date: str
    summary: ReconciliationReportSummary
    mismatches: list[ReconciliationMismatch]
    errors: list[ReconciliationError] = []
