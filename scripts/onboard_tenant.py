#!/usr/bin/env python3
"""Onboard a tenant, provider config, and tenant API key in one command."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.database import async_session_maker
from app.models.enums import Environment, Provider
from app.schemas.tenant import ConfigureProviderRequest, TenantCreate
from app.services.tenant_service import TenantService


DEFAULT_SCOPES = [
    "payments:write",
    "payments:read",
    "refunds:write",
    "refunds:read",
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Create a tenant, attach provider credentials, and issue a tenant API key."
    )
    parser.add_argument("--name", required=True, help="Company or tenant display name.")
    parser.add_argument("--slug", required=True, help="Unique tenant slug, for example abc-travels.")
    parser.add_argument(
        "--provider",
        required=True,
        choices=[provider.value for provider in Provider],
        help="Payment provider to configure.",
    )
    parser.add_argument(
        "--credentials-json",
        required=True,
        help='Provider credentials as JSON, for example {"key_id":"...","key_secret":"..."}',
    )
    parser.add_argument(
        "--key-name",
        default="Default Tenant Key",
        help="Human-readable name for the generated tenant API key.",
    )
    parser.add_argument(
        "--environment",
        default="test",
        choices=[environment.value for environment in Environment],
        help="Environment label for the tenant API key.",
    )
    parser.add_argument(
        "--scopes",
        default=",".join(DEFAULT_SCOPES),
        help="Comma-separated scopes for the tenant API key.",
    )
    parser.add_argument(
        "--expires-days",
        type=int,
        default=None,
        help="Optional number of days until the tenant API key expires.",
    )
    return parser.parse_args()


def parse_credentials(raw: str) -> dict[str, str]:
    try:
        credentials = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise SystemExit(f"Invalid --credentials-json value: {exc}") from exc
    if not isinstance(credentials, dict) or not credentials:
        raise SystemExit("--credentials-json must decode to a non-empty JSON object.")
    normalized: dict[str, str] = {}
    for key, value in credentials.items():
        if not isinstance(key, str) or not isinstance(value, str):
            raise SystemExit("--credentials-json keys and values must be strings.")
        normalized[key] = value
    return normalized


async def onboard_tenant(args: argparse.Namespace) -> None:
    credentials = parse_credentials(args.credentials_json)
    scopes = [scope.strip() for scope in args.scopes.split(",") if scope.strip()]
    expires_at = (
        datetime.now(timezone.utc) + timedelta(days=args.expires_days)
        if args.expires_days is not None
        else None
    )

    async with async_session_maker() as session:
        service = TenantService(session)
        tenant = await service.create_tenant(TenantCreate(name=args.name, slug=args.slug))
        provider_config = await service.add_provider_config(
            tenant.id,
            ConfigureProviderRequest(
                provider=Provider(args.provider),
                credentials=credentials,
                is_default=True,
            ),
        )
        api_key, raw_key = await service.create_api_key(
            name=args.key_name,
            environment=Environment(args.environment),
            scopes=scopes,
            tenant_id=tenant.id,
            tenant_slug=tenant.slug,
            expires_at=expires_at,
        )

    print("Tenant onboarding completed successfully.")
    print()
    print("Tenant")
    print(f"  ID: {tenant.id}")
    print(f"  Name: {tenant.name}")
    print(f"  Slug: {tenant.slug}")
    print()
    print("Provider Config")
    print(f"  Provider: {provider_config.provider.value}")
    print(f"  Default: {provider_config.is_default}")
    print()
    print("Tenant API Key")
    print(f"  Key ID: {api_key.id}")
    print(f"  Environment: {api_key.environment.value}")
    print(f"  Scopes: {', '.join(api_key.scopes)}")
    print(f"  Expires: {api_key.expires_at}")
    print()
    print("Distribute These Values To The Integrating Project")
    print(f"  PAYMENT_SERVICE_BASE_URL=http://localhost:8000")
    print(f"  PAYMENT_SERVICE_TENANT_ID={tenant.id}")
    print(f"  PAYMENT_SERVICE_TENANT_KEY={raw_key}")


if __name__ == "__main__":
    asyncio.run(onboard_tenant(parse_args()))
