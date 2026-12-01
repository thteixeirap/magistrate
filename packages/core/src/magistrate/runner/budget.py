"""The cost budget of a run (NFR-03, CI-05, ADR-0012 D5).

The spent amount is the `usage.cost_usd` the target reported for the pairs executed in this
invocation: pairs from the cache or from a journal cost nothing. The cost is only known when the
target answers, so a run can pass the limit by the pairs in flight.
"""

from collections.abc import Sequence

from magistrate_contracts import CaseResult

__all__ = ["Budget", "BudgetExceeded", "effective_limit", "estimate_cost"]


class BudgetExceeded(Exception):  # noqa: N818 - the name the spec gives it
    """The run spent more than its limit; it stopped starting pairs."""

    def __init__(self, spent: float, limit: float) -> None:
        self.spent = spent
        self.limit = limit
        super().__init__(f"cost budget exceeded: spent {spent:.4f} USD, limit {limit:.4f} USD")


def effective_limit(configured: float | None, requested: float | None) -> float | None:
    """The lower of `run.max_cost_usd` and the limit asked for this execution."""
    limits = [limit for limit in (configured, requested) if limit is not None]
    return min(limits) if limits else None


class Budget:
    """Counts the cost reported by the executed pairs against `limit` (`None`: only counts)."""

    def __init__(self, limit: float | None = None) -> None:
        self.limit = limit
        self.spent = 0.0
        self.reported = False
        """True once a pair reported a `cost_usd`: otherwise the limit cannot be enforced."""
        self.pairs = 0
        """How many executed pairs were counted (cache and journal pairs never are)."""

    def add(self, cost_usd: float | None) -> None:
        """Count one executed pair; raise `BudgetExceeded` when the total passes the limit."""
        self.pairs += 1
        if cost_usd is not None:
            self.reported = True
            self.spent += cost_usd
        if self.limit is not None and self.spent > self.limit:
            raise BudgetExceeded(self.spent, self.limit)


def estimate_cost(reference: Sequence[CaseResult], pairs: int) -> float | None:
    """Mean reported cost per result of `reference` times `pairs`; `None` without a reference."""
    if not reference:
        return None
    total = sum(
        result.outcome.usage.cost_usd
        for result in reference
        if result.outcome is not None and result.outcome.usage.cost_usd is not None
    )
    return float(total) / len(reference) * pairs
