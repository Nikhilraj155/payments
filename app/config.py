from functools import lru_cache
from typing import Optional

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    database_url: str = "postgresql+asyncpg://payment:payment@localhost:5432/payment_service"
    redis_url: str = "redis://localhost:6379/0"
    encryption_key: str
    encryption_key_previous: Optional[str] = None
    webhook_base_url: str = "http://localhost:8000"
    public_base_url: Optional[str] = None
    rate_limit_per_key: int = 100
    rate_limit_window_seconds: int = 60
    webhook_rate_limit_per_ip: int = 120
    tenant_create_rate_limit_per_ip: int = 5
    stripe_webhook_tolerance_seconds: int = 300
    max_request_body_bytes: int = 1_048_576
    reconciliation_interval_minutes: int = 15
    reconciliation_stuck_threshold_minutes: int = 30
    db_pool_size: int = 10
    db_max_overflow: int = 20
    db_pool_recycle: int = 300
    redis_max_connections: int = 50
    log_level: str = "INFO"
    request_log_retention_days: int = 30
    app_name: str = "Payment Service"
    app_version: str = "1.0.0"
    debug: bool = False

    @field_validator("debug", mode="before")
    @classmethod
    def parse_debug(cls, value: object) -> bool:
        if isinstance(value, str) and value.lower() in {"release", "prod", "production"}:
            return False
        return bool(value) if isinstance(value, bool) else value

    @field_validator("encryption_key", "encryption_key_previous")
    @classmethod
    def validate_encryption_key(cls, value: Optional[str]) -> Optional[str]:
        if value is None or value == "":
            return None
        if value == "0" * 64:
            raise ValueError("ENCRYPTION_KEY must be a generated 32-byte hex key, not the template value")
        try:
            key = bytes.fromhex(value)
        except ValueError as exc:
            raise ValueError("ENCRYPTION_KEY must be valid hex") from exc
        if len(key) != 32:
            raise ValueError("ENCRYPTION_KEY must be a 32-byte hex value")
        # Reject low-entropy keys (all same byte, e.g. "1111...1111")
        if len(set(key)) < 8:
            raise ValueError(
                "ENCRYPTION_KEY has too little entropy — use a cryptographically random key: "
                "python -c \"import secrets; print(secrets.token_hex(32))\""
            )
        return value


@lru_cache
def get_settings() -> Settings:
    """Return cached settings."""

    return Settings()
