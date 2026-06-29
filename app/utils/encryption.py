import json
import logging
import os
from typing import Any, Optional

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.config import get_settings

logger = logging.getLogger(__name__)


class DecryptionError(Exception):
    """Failed to decrypt data."""


def _key_from_hex(value: str) -> bytes:
    key = bytes.fromhex(value)
    if len(key) != 32:
        raise ValueError("ENCRYPTION_KEY must be a 32-byte hex value")
    return key


def get_encryption_key() -> bytes:
    return _key_from_hex(get_settings().encryption_key)


def get_previous_encryption_key() -> Optional[bytes]:
    previous = get_settings().encryption_key_previous
    return _key_from_hex(previous) if previous else None


def encrypt_credentials(data: dict[str, Any]) -> bytes:
    aesgcm = AESGCM(get_encryption_key())
    nonce = os.urandom(12)
    ciphertext = aesgcm.encrypt(nonce, json.dumps(data).encode("utf-8"), None)
    return nonce + ciphertext


def decrypt_with_key(encrypted_data: bytes, key: bytes) -> dict[str, Any]:
    aesgcm = AESGCM(key)
    plaintext = aesgcm.decrypt(encrypted_data[:12], encrypted_data[12:], None)
    return json.loads(plaintext.decode("utf-8"))


def decrypt_credentials(encrypted_data: bytes) -> dict[str, Any]:
    current_key = get_encryption_key()
    previous_key = get_previous_encryption_key()
    for index, key in enumerate((current_key, previous_key)):
        if key is None:
            continue
        try:
            result = decrypt_with_key(encrypted_data, key)
            if index == 1:
                logger.warning("Credentials decrypted with ENCRYPTION_KEY_PREVIOUS; re-encryption is recommended.")
            return result
        except InvalidTag:
            continue
    raise DecryptionError("Failed to decrypt credentials with current or previous key")
