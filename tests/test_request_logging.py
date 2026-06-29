from app.api.middleware.logging import sanitize_body


def test_sanitize_body_redacts_nested_sensitive_fields():
    body = {
        "name": "merchant",
        "credentials": {
            "key_id": "rzp_test_123",
            "key_secret": "secret",
        },
        "nested": [{"webhook_secret": "whsec_123"}],
    }

    sanitized = sanitize_body(body)

    assert sanitized["name"] == "merchant"
    assert sanitized["credentials"] == "***REDACTED***"
    assert sanitized["nested"][0]["webhook_secret"] == "***REDACTED***"
