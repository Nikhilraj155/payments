import asyncio
import logging

from sqlalchemy import select

from app.database import async_session_maker
from app.models import ProviderConfig
from app.utils.encryption import decrypt_credentials, encrypt_credentials

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


async def rotate_encryption_key():
    """Re-encrypt all provider credentials with the current ENCRYPTION_KEY."""

    async with async_session_maker() as db:
        result = await db.execute(select(ProviderConfig))
        configs = result.scalars().all()
        success_count = 0
        error_count = 0
        for config in configs:
            try:
                config.credentials = encrypt_credentials(decrypt_credentials(config.credentials))
                success_count += 1
            except Exception as exc:
                error_count += 1
                logger.error("Failed to re-encrypt config %s: %s", config.id, exc)
        await db.commit()
        return {"total": len(configs), "success": success_count, "errors": error_count}


def main():
    result = asyncio.run(rotate_encryption_key())
    print(f"Rotation complete: {result}")


if __name__ == "__main__":
    main()
