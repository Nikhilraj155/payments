#!/usr/bin/env python3
"""Synchronous bootstrap script to create admin API keys."""

import argparse
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.config import get_settings
from app.models import APIKey
from app.models.enums import Environment
from app.utils.security import generate_api_key, hash_api_key


def create_admin_key(create_new: bool = False, environment: str = "test") -> None:
    env = Environment.LIVE if environment.lower() == "live" else Environment.TEST
    settings = get_settings()
    db_url = settings.database_url.replace("+asyncpg", "")

    engine = create_engine(db_url, pool_pre_ping=True)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    with SessionLocal() as session:
        result = session.execute(select(APIKey).where(APIKey.is_admin.is_(True)))
        existing_admins = result.scalars().all()
        existing_admin = existing_admins[0] if existing_admins else None

        if existing_admin and not create_new:
            print("Admin key already exists.")
            print(f"Key ID: {existing_admin.id}")
            print(f"Name: {existing_admin.name}")
            print(f"Environment: {existing_admin.environment.value}")
            print(f"Total admin keys: {len(existing_admins)}")
            print()
            print("The original key cannot be recovered because only its hash is stored.")
            print("Run `python create_admin_key_sync.py --create-new` to generate another admin key.")
            return

        key, prefix = generate_api_key(environment, None)
        now = datetime.now(timezone.utc)
        admin_key = APIKey(
            id=str(uuid.uuid4()),
            tenant_id=None,
            key_hash=hash_api_key(key),
            key_prefix=prefix,
            name="Initial Admin Key" if not existing_admin else "Additional Admin Key",
            environment=env,
            scopes=["tenants:create", "tenants:read", "api-keys:create", "api-keys:read"],
            is_admin=True,
            expires_at=now + timedelta(days=365),
        )

        session.add(admin_key)
        session.commit()
        session.refresh(admin_key)

        print("Admin API key created successfully.")
        print(f"Key ID: {admin_key.id}")
        print(f"Name: {admin_key.name}")
        print(f"Environment: {admin_key.environment.value}")
        print(f"Scopes: {', '.join(admin_key.scopes)}")
        print(f"Expires: {admin_key.expires_at}")
        print()
        print("API Key (save this securely - it will not be shown again):")
        print(f"Authorization: Bearer {key}")
        print()
        print("Use this key in Swagger's Authorize button or the Authorization header.")

    engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Create an admin API key.")
    parser.add_argument("--create-new", action="store_true", help="Create a new admin key even if one exists.")
    parser.add_argument("--environment", default="test", choices=["test", "live"], help="Key environment (default: test)")
    args = parser.parse_args()
    create_admin_key(create_new=args.create_new, environment=args.environment)
