import hashlib
import hmac
import secrets

# HMAC key for API key hashing — derived from the app's encryption key.
# This prevents rainbow table attacks if the database is compromised.
_HASH_PEPPER: bytes | None = None


def _get_pepper() -> bytes:
    global _HASH_PEPPER
    if _HASH_PEPPER is None:
        from app.config import get_settings
        _HASH_PEPPER = hashlib.sha256(
            f"api-key-pepper:{get_settings().encryption_key}".encode()
        ).digest()
    return _HASH_PEPPER


def hash_api_key(key: str) -> str:
    return hmac.new(_get_pepper(), key.encode("utf-8"), hashlib.sha256).hexdigest()


def generate_api_key(environment: str, tenant_slug: str | None = None) -> tuple[str, str]:
    prefix = "sk_live" if environment == "live" else "sk_test"
    tenant_part = tenant_slug or "admin"
    secret = secrets.token_urlsafe(32)
    key = f"{prefix}_{tenant_part}_{secret}"
    return key, key[:20]


def stable_hash(payload: str) -> str:
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
