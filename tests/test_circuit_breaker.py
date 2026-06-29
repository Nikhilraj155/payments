"""Tests for circuit breaker pattern."""

import pytest

from app.utils.circuit_breaker import ProviderCircuitBreaker, CircuitState
from app.utils.exceptions import ProviderUnavailableError
from tests.conftest import FakeRedis


async def test_call_success_returns_result(monkeypatch):
    monkeypatch.setattr("app.utils.circuit_breaker.get_redis", FakeRedis)
    cb = ProviderCircuitBreaker(failure_threshold=3, recovery_seconds=10)

    result = await cb.call("stripe", lambda: _async_return("ok"))
    assert result == "ok"


async def test_call_failure_increments_count(monkeypatch):
    monkeypatch.setattr("app.utils.circuit_breaker.get_redis", FakeRedis)
    cb = ProviderCircuitBreaker(failure_threshold=3, recovery_seconds=10)

    with pytest.raises(RuntimeError):
        await cb.call("stripe", lambda: _async_raise(RuntimeError("boom")))

    state = cb._states["stripe"]
    assert state.failures >= 1


async def test_circuit_opens_after_threshold(monkeypatch):
    shared_redis = FakeRedis()
    monkeypatch.setattr("app.utils.circuit_breaker.get_redis", lambda: shared_redis)
    cb = ProviderCircuitBreaker(failure_threshold=2, recovery_seconds=60)

    for _ in range(2):
        with pytest.raises(RuntimeError):
            await cb.call("paytm", lambda: _async_raise(RuntimeError("fail")))

    with pytest.raises(ProviderUnavailableError, match="circuit breaker is open"):
        await cb.call("paytm", lambda: _async_return("ok"))


async def test_circuit_resets_on_success(monkeypatch):
    monkeypatch.setattr("app.utils.circuit_breaker.get_redis", FakeRedis)
    cb = ProviderCircuitBreaker(failure_threshold=3, recovery_seconds=10)

    # One failure
    with pytest.raises(RuntimeError):
        await cb.call("razorpay", lambda: _async_raise(RuntimeError("fail")))

    # Then success
    result = await cb.call("razorpay", lambda: _async_return("recovered"))
    assert result == "recovered"

    state = cb._states["razorpay"]
    assert state.failures == 0
    assert state.opened_until is None


async def test_different_providers_have_independent_state(monkeypatch):
    shared_redis = FakeRedis()
    monkeypatch.setattr("app.utils.circuit_breaker.get_redis", lambda: shared_redis)
    cb = ProviderCircuitBreaker(failure_threshold=2, recovery_seconds=60)

    # Break stripe
    for _ in range(2):
        with pytest.raises(RuntimeError):
            await cb.call("stripe", lambda: _async_raise(RuntimeError("fail")))

    # Razorpay should still work
    result = await cb.call("razorpay", lambda: _async_return("ok"))
    assert result == "ok"

    # Stripe should be open
    with pytest.raises(ProviderUnavailableError):
        await cb.call("stripe", lambda: _async_return("ok"))


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

async def _async_return(value):
    return value


async def _async_raise(exc):
    raise exc
