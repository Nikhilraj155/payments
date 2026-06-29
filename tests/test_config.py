import secrets

import pytest
from pydantic import ValidationError

from app.config import Settings


def test_encryption_key_rejects_template_value():
    with pytest.raises(ValidationError):
        Settings(encryption_key="0" * 64)


def test_encryption_key_accepts_generated_32_byte_hex():
    key = secrets.token_hex(32)
    settings = Settings(encryption_key=key)
    assert settings.encryption_key == key


def test_encryption_key_rejects_low_entropy():
    with pytest.raises(ValidationError, match="entropy"):
        Settings(encryption_key="1" * 64)


def test_encryption_key_rejects_repeated_byte():
    with pytest.raises(ValidationError, match="entropy"):
        Settings(encryption_key="ab" * 32)
