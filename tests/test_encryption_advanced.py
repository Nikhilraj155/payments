"""Advanced encryption tests — rotation, error handling."""

import json
import os

import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.utils.encryption import (
    DecryptionError,
    decrypt_credentials,
    decrypt_with_key,
    encrypt_credentials,
)


def _encrypt_with_key(data: dict, key: bytes) -> bytes:
    """Helper: encrypt data with a specific key (bypassing settings)."""
    aesgcm = AESGCM(key)
    nonce = os.urandom(12)
    ciphertext = aesgcm.encrypt(nonce, json.dumps(data).encode(), None)
    return nonce + ciphertext


class TestEncryptDecryptRoundtrip:
    def test_basic_roundtrip(self):
        data = {"key_id": "rzp_test", "key_secret": "secret_123"}
        encrypted = encrypt_credentials(data)
        decrypted = decrypt_credentials(encrypted)
        assert decrypted == data

    def test_encrypted_does_not_contain_plaintext(self):
        data = {"password": "super_secret_value"}
        encrypted = encrypt_credentials(data)
        assert b"super_secret_value" not in encrypted

    def test_different_encryptions_produce_different_output(self):
        data = {"key": "value"}
        enc1 = encrypt_credentials(data)
        enc2 = encrypt_credentials(data)
        assert enc1 != enc2  # Different nonces


class TestKeyOperations:
    def test_wrong_key_fails(self):
        key_a = os.urandom(32)
        key_b = os.urandom(32)
        encrypted = _encrypt_with_key({"test": "data"}, key_a)

        with pytest.raises(Exception):
            decrypt_with_key(encrypted, key_b)

    def test_corrupted_ciphertext_fails(self):
        key = os.urandom(32)
        encrypted = _encrypt_with_key({"test": "data"}, key)
        corrupted = encrypted[:-4] + b"\x00\x00\x00\x00"

        with pytest.raises(Exception):
            decrypt_with_key(corrupted, key)

    def test_empty_data_roundtrip(self):
        key = os.urandom(32)
        encrypted = _encrypt_with_key({}, key)
        result = decrypt_with_key(encrypted, key)
        assert result == {}


class TestKeyRotation:
    def test_decrypt_with_previous_key(self, monkeypatch):
        old_key = os.urandom(32)
        new_key = os.urandom(32)

        encrypted = _encrypt_with_key({"secret": "data"}, old_key)

        monkeypatch.setattr("app.utils.encryption.get_encryption_key", lambda: new_key)
        monkeypatch.setattr("app.utils.encryption.get_previous_encryption_key", lambda: old_key)

        result = decrypt_credentials(encrypted)
        assert result == {"secret": "data"}

    def test_fails_when_neither_key_works(self, monkeypatch):
        wrong_key_a = os.urandom(32)
        wrong_key_b = os.urandom(32)
        actual_key = os.urandom(32)

        encrypted = _encrypt_with_key({"test": "data"}, actual_key)

        monkeypatch.setattr("app.utils.encryption.get_encryption_key", lambda: wrong_key_a)
        monkeypatch.setattr("app.utils.encryption.get_previous_encryption_key", lambda: wrong_key_b)

        with pytest.raises(DecryptionError, match="Failed to decrypt"):
            decrypt_credentials(encrypted)

    def test_current_key_preferred_over_previous(self, monkeypatch):
        current_key = os.urandom(32)
        previous_key = os.urandom(32)

        encrypted = _encrypt_with_key({"test": "data"}, current_key)

        monkeypatch.setattr("app.utils.encryption.get_encryption_key", lambda: current_key)
        monkeypatch.setattr("app.utils.encryption.get_previous_encryption_key", lambda: previous_key)

        result = decrypt_credentials(encrypted)
        assert result == {"test": "data"}
