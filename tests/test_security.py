"""Tests for API key generation and hashing."""

from app.utils.security import generate_api_key, hash_api_key, stable_hash


class TestApiKeyGeneration:
    def test_test_environment_prefix(self):
        key, prefix = generate_api_key("test", "my-tenant")
        assert key.startswith("sk_test_")
        assert prefix.startswith("sk_test_")

    def test_live_environment_prefix(self):
        key, prefix = generate_api_key("live", "my-tenant")
        assert key.startswith("sk_live_")

    def test_includes_tenant_slug(self):
        key, prefix = generate_api_key("test", "acme-corp")
        assert "acme-corp" in key

    def test_no_tenant_slug(self):
        key, prefix = generate_api_key("test", None)
        assert key.startswith("sk_test_")

    def test_unique_keys(self):
        key1, _ = generate_api_key("test", "t")
        key2, _ = generate_api_key("test", "t")
        assert key1 != key2

    def test_key_length_reasonable(self):
        key, _ = generate_api_key("test", "tenant")
        assert len(key) > 20


class TestApiKeyHashing:
    def test_hash_is_deterministic(self):
        assert hash_api_key("sk_test_123") == hash_api_key("sk_test_123")

    def test_hash_is_hex(self):
        h = hash_api_key("sk_test_123")
        int(h, 16)  # Should not raise

    def test_different_keys_different_hashes(self):
        assert hash_api_key("key_a") != hash_api_key("key_b")

    def test_hash_uses_pepper(self):
        """Hash should differ from plain SHA256 — proves pepper is used."""
        import hashlib
        plain_sha = hashlib.sha256("sk_test_123".encode()).hexdigest()
        peppered = hash_api_key("sk_test_123")
        assert plain_sha != peppered


class TestStableHash:
    def test_deterministic(self):
        assert stable_hash("hello") == stable_hash("hello")

    def test_different_input_different_hash(self):
        assert stable_hash("a") != stable_hash("b")
