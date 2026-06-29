from app.utils.encryption import decrypt_credentials, encrypt_credentials


def test_encrypt_decrypt_roundtrip():
    original = {"key_id": "rzp_test_123", "key_secret": "secret_456"}
    encrypted = encrypt_credentials(original)

    assert b"rzp_test_123" not in encrypted
    assert decrypt_credentials(encrypted) == original
