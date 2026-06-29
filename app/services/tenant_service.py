from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import APIKey, ProviderConfig, Tenant
from app.models.enums import Environment, Provider
from app.schemas.tenant import ConfigureProviderRequest, TenantCreate
from app.utils.encryption import decrypt_credentials, encrypt_credentials
from app.utils.exceptions import ConflictError, NotFoundError
from app.utils.security import generate_api_key, hash_api_key


class TenantService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create_tenant(self, data: TenantCreate) -> Tenant:
        existing = await self.db.execute(select(Tenant).where(Tenant.slug == data.slug))
        if existing.scalar_one_or_none():
            raise ConflictError("Tenant slug already exists", {"slug": data.slug})

        tenant = Tenant(name=data.name, slug=data.slug)
        self.db.add(tenant)
        try:
            await self.db.commit()
        except IntegrityError as exc:
            await self.db.rollback()
            raise ConflictError("Tenant slug already exists", {"slug": data.slug}) from exc
        await self.db.refresh(tenant)
        return tenant

    async def add_provider_config(self, tenant_id: str, data: ConfigureProviderRequest) -> ProviderConfig:
        await self.get_tenant(tenant_id)
        if data.is_default:
            await self.db.execute(
                update(ProviderConfig)
                .where(
                    ProviderConfig.tenant_id == tenant_id,
                    ProviderConfig.provider == data.provider,
                )
                .values(is_default=False)
            )
        config = ProviderConfig(
            tenant_id=tenant_id,
            provider=data.provider,
            credentials=encrypt_credentials(data.credentials),
            is_default=data.is_default,
        )
        self.db.add(config)
        await self.db.commit()
        await self.db.refresh(config)
        return config

    async def get_tenant(self, tenant_id: str) -> Tenant:
        tenant = await self.db.get(Tenant, tenant_id)
        if not tenant or not tenant.is_active:
            raise NotFoundError("Tenant not found")
        return tenant

    async def get_provider_credentials(self, tenant_id: str, provider: Provider) -> dict:
        result = await self.db.execute(
            select(ProviderConfig)
            .where(
                ProviderConfig.tenant_id == tenant_id,
                ProviderConfig.provider == provider,
                ProviderConfig.is_active.is_(True),
            )
            .order_by(ProviderConfig.is_default.desc(), ProviderConfig.created_at.desc())
        )
        config = result.scalars().first()
        if not config:
            raise NotFoundError(f"Provider config not found for {provider.value}")
        return decrypt_credentials(config.credentials)

    async def list_provider_configs(self, tenant_id: str) -> list[ProviderConfig]:
        await self.get_tenant(tenant_id)
        result = await self.db.execute(
            select(ProviderConfig)
            .where(ProviderConfig.tenant_id == tenant_id)
            .order_by(ProviderConfig.created_at.asc())
        )
        return list(result.scalars().all())

    async def create_api_key(
        self,
        *,
        name: str,
        environment: Environment,
        scopes: list[str],
        tenant_id: str | None = None,
        tenant_slug: str | None = None,
        is_admin: bool = False,
        expires_at: datetime | None = None,
    ) -> tuple[APIKey, str]:
        key, prefix = generate_api_key(environment.value, tenant_slug)
        api_key = APIKey(
            tenant_id=tenant_id,
            key_hash=hash_api_key(key),
            key_prefix=prefix,
            name=name,
            environment=environment,
            scopes=scopes,
            is_admin=is_admin,
            expires_at=expires_at,
        )
        self.db.add(api_key)
        await self.db.commit()
        await self.db.refresh(api_key)
        return api_key, key
