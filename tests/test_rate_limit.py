from app.dependencies import AuthenticatedRequest, enforce_rate_limit
from app.utils.exceptions import RateLimitExceededError


class FakeResponse:
    def __init__(self):
        self.headers = {}


class FakeRedis:
    def __init__(self):
        self.count = 0

    async def incr(self, key: str) -> int:
        self.count += 1
        return self.count

    async def expireat(self, key: str, reset_at: int) -> None:
        return None

    async def aclose(self) -> None:
        return None


async def test_rate_limit_sets_headers_and_blocks_after_limit(monkeypatch):
    fake_redis = FakeRedis()

    monkeypatch.setattr("app.dependencies.get_redis", lambda: fake_redis)
    monkeypatch.setattr("app.dependencies.get_settings", lambda: type(
        "Settings",
        (),
        {
            "redis_url": "redis://localhost:6379/0",
            "rate_limit_per_key": 1,
            "rate_limit_window_seconds": 60,
        },
    )())

    auth = AuthenticatedRequest("key_123", "tenant_123", False, [])
    first_response = FakeResponse()
    second_response = FakeResponse()

    await enforce_rate_limit(auth, first_response)

    assert first_response.headers["X-RateLimit-Limit"] == "1"
    assert first_response.headers["X-RateLimit-Remaining"] == "0"

    try:
        await enforce_rate_limit(auth, second_response)
    except RateLimitExceededError as exc:
        assert exc.code == "RATE_LIMIT_EXCEEDED"
    else:
        raise AssertionError("Expected RateLimitError")
