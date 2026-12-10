"""Async per-provider rate limiter."""

import asyncio
import time

_shared_limiters: dict[str, "AsyncRateLimiter"] = {}


def get_shared_rate_limiter(name: str, calls_per_second: float) -> "AsyncRateLimiter":
    """Return the process-wide limiter for ``name``, creating it on first use.

    Providers are constructed per request/job, so a per-instance limiter
    would reset its spacing for every caller and could not enforce the
    provider's rate limit across concurrent requests. Sharing one limiter
    per provider id makes throttling effective process-wide.
    """
    limiter = _shared_limiters.get(name)
    if limiter is None:
        limiter = AsyncRateLimiter(calls_per_second=calls_per_second)
        _shared_limiters[name] = limiter
    return limiter


class AsyncRateLimiter:
    """Enforces a minimum interval between consecutive requests."""

    def __init__(self, calls_per_second: float = 3.0) -> None:
        self._interval = 1.0 / max(calls_per_second, 0.1)
        self._lock = asyncio.Lock()
        self._last_call = 0.0

    async def acquire(self) -> None:
        async with self._lock:
            now = time.monotonic()
            wait = self._interval - (now - self._last_call)
            if wait > 0:
                await asyncio.sleep(wait)
            self._last_call = time.monotonic()
