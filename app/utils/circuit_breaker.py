from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Awaitable, Callable, TypeVar

import logging

from redis.exceptions import RedisError

from app.utils.exceptions import ProviderUnavailableError
from app.utils.redis_client import get_redis

logger = logging.getLogger(__name__)

T = TypeVar("T")


@dataclass
class CircuitState:
    failures: int = 0
    opened_until: datetime | None = None


class ProviderCircuitBreaker:
    """Small in-process circuit breaker per provider."""

    def __init__(self, failure_threshold: int = 5, recovery_seconds: int = 60):
        self.failure_threshold = failure_threshold
        self.recovery_seconds = recovery_seconds
        self._states: dict[str, CircuitState] = defaultdict(CircuitState)

    async def get_state(self, provider: str) -> CircuitState:
        state = self._states[provider]
        client = get_redis()
        try:
            stored = await client.hgetall(f"circuit-breaker:{provider}")
        except RedisError:
            logger.warning("Circuit breaker Redis unavailable for provider=%s, using in-memory state", provider)
            return state
        if stored:
            state.failures = int(stored.get("failures", state.failures))
            opened_until = stored.get("opened_until")
            state.opened_until = (
                datetime.fromisoformat(opened_until) if opened_until else None
            )
        self._states[provider] = state
        return state

    async def _record_failure(self, provider: str) -> CircuitState:
        client = get_redis()
        try:
            key = f"circuit-breaker:{provider}"
            failures = await client.hincrby(key, "failures", 1)
            opened_until = None
            if failures >= self.failure_threshold:
                opened_until = datetime.now(timezone.utc) + timedelta(seconds=self.recovery_seconds)
                await client.hset(key, "opened_until", opened_until.isoformat())
                logger.error("Circuit breaker OPENED for provider=%s after %d failures, recovery in %ds", provider, failures, self.recovery_seconds)
            await client.expire(key, self.recovery_seconds * 5)
        except RedisError:
            state = self._states[provider]
            state.failures += 1
            if state.failures >= self.failure_threshold:
                state.opened_until = datetime.now(timezone.utc) + timedelta(seconds=self.recovery_seconds)
            return state
        state = CircuitState(failures=failures, opened_until=opened_until)
        self._states[provider] = state
        return state

    async def _record_success(self, provider: str) -> CircuitState:
        client = get_redis()
        state = CircuitState()
        try:
            await client.hset(
                f"circuit-breaker:{provider}",
                mapping={"failures": "0", "opened_until": ""},
            )
            await client.expire(f"circuit-breaker:{provider}", self.recovery_seconds * 5)
        except RedisError:
            pass
        self._states[provider] = state
        return state

    def is_open(self, provider: str) -> bool:
        state = self._states[provider]
        return bool(state.opened_until and state.opened_until > datetime.now(timezone.utc))

    async def call(self, provider: str, operation: Callable[[], Awaitable[T]]) -> T:
        state = await self.get_state(provider)
        if state.opened_until and state.opened_until > datetime.now(timezone.utc):
            logger.warning("Circuit breaker OPEN for provider=%s until=%s failures=%d", provider, state.opened_until, state.failures)
            raise ProviderUnavailableError(f"{provider} circuit breaker is open", provider)

        try:
            result = await operation()
        except Exception:
            await self._record_failure(provider)
            raise

        await self._record_success(provider)
        return result


provider_circuit_breaker = ProviderCircuitBreaker()
