"""Token bucket limiting how many attempts start per second (RUN-02, design D8)."""

import asyncio
import math

from magistrate.runner.clock import Clock

__all__ = ["TokenBucket"]


class TokenBucket:
    """`rate` tokens per second, holding at most `max(1, floor(rate))`; it starts full.

    Waiters are served in arrival order: the lock is held while sleeping, so a late caller
    cannot take a token that an earlier one is waiting for.
    """

    def __init__(self, rate: float, clock: Clock) -> None:
        if rate <= 0:
            msg = f"rate must be positive, got {rate}"
            raise ValueError(msg)
        self.rate = rate
        self.burst = max(1, math.floor(rate))
        self._clock = clock
        self._tokens = float(self.burst)
        self._updated = clock.monotonic()
        self._lock = asyncio.Lock()

    def _refill(self) -> None:
        now = self._clock.monotonic()
        self._tokens = min(self.burst, self._tokens + (now - self._updated) * self.rate)
        self._updated = now

    async def acquire(self) -> None:
        async with self._lock:
            self._refill()
            if self._tokens < 1:
                await self._clock.sleep((1 - self._tokens) / self.rate)
                self._refill()
            # Guard against float rounding after the sleep: the token is due.
            self._tokens = max(0.0, self._tokens - 1)
