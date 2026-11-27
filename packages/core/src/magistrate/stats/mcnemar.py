"""Paired binary comparison: exact McNemar test and Newcombe interval (STA-02).

Counts follow the paired 2x2 table of one metric over the same cases:

    both     = base 1, head 1      base_only = base 1, head 0
    head_only = base 0, head 1     neither   = base 0, head 0

Differences are always `head - base`.
"""

import math
from dataclasses import dataclass

from scipy.stats import binomtest

from magistrate.stats.intervals import Interval, wilson_interval

__all__ = ["PairedCounts", "mcnemar_exact_p", "newcombe_interval"]


@dataclass(frozen=True, slots=True)
class PairedCounts:
    both: int
    base_only: int
    head_only: int
    neither: int

    @property
    def n(self) -> int:
        return self.both + self.base_only + self.head_only + self.neither

    @property
    def discordant(self) -> int:
        return self.base_only + self.head_only

    @property
    def difference(self) -> float:
        """Head rate minus base rate."""
        return (self.head_only - self.base_only) / self.n


def mcnemar_exact_p(counts: PairedCounts) -> float:
    """Two-sided exact McNemar p-value: a binomial test on the discordant pairs."""
    if counts.discordant == 0:
        return 1.0
    return float(binomtest(counts.head_only, counts.discordant, 0.5).pvalue)


def newcombe_interval(counts: PairedCounts, confidence: float) -> Interval:
    """Newcombe (1998, method 10) interval for the paired difference `head - base`.

    Combines the Wilson intervals of both rates with the correlation of the pairs.
    """
    n = counts.n
    base = (counts.both + counts.base_only) / n
    head = (counts.both + counts.head_only) / n
    base_ci = wilson_interval(counts.both + counts.base_only, n, confidence)
    head_ci = wilson_interval(counts.both + counts.head_only, n, confidence)
    margins = (
        (counts.both + counts.base_only)
        * (counts.head_only + counts.neither)
        * (counts.both + counts.head_only)
        * (counts.base_only + counts.neither)
    )
    phi = 0.0
    if margins > 0:
        phi = (counts.both * counts.neither - counts.base_only * counts.head_only) / math.sqrt(
            margins
        )
    difference = head - base
    head_down, head_up = head - head_ci.low, head_ci.high - head
    base_down, base_up = base - base_ci.low, base_ci.high - base
    low = difference - math.sqrt(
        max(0.0, head_down**2 - 2 * phi * head_down * base_up + base_up**2)
    )
    high = difference + math.sqrt(
        max(0.0, head_up**2 - 2 * phi * head_up * base_down + base_down**2)
    )
    return Interval(max(-1.0, low), min(1.0, high))
