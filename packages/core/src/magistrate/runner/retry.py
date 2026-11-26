"""Retry policy: exponential backoff with full jitter (RUN-07, design D7, ADR-0004).

Pure: the caller sleeps. Only infrastructure failures are retried; the contracts mark them with
the `retryable` class attribute.
"""

import random
from dataclasses import dataclass

from magistrate_contracts import TargetResult

__all__ = ["BACKOFF_BASE_S", "BACKOFF_CAP_S", "RetryPolicy"]

BACKOFF_BASE_S = 1.0
BACKOFF_CAP_S = 30.0


@dataclass(frozen=True, slots=True)
class RetryPolicy:
    """Up to `retries` extra attempts after the first one."""

    retries: int
    base: float = BACKOFF_BASE_S
    cap: float = BACKOFF_CAP_S

    @property
    def max_attempts(self) -> int:
        return self.retries + 1

    def ceiling(self, failed_attempt: int) -> float:
        """Upper bound of the wait after attempt `failed_attempt` (1-based) failed."""
        if failed_attempt < 1:
            msg = f"attempts are 1-based, got {failed_attempt}"
            raise ValueError(msg)
        return min(self.cap, self.base * 2.0 ** (failed_attempt - 1))

    def delay(self, failed_attempt: int, rng: random.Random) -> float:
        """Seconds to wait before attempt `failed_attempt + 1`: uniform in [0, ceiling]."""
        return rng.uniform(0.0, self.ceiling(failed_attempt))

    def should_retry(self, result: TargetResult, attempt: int) -> bool:
        """Whether to run another attempt after `attempt` (1-based) produced `result`."""
        return result.retryable and attempt < self.max_attempts
