"""Paired comparison of one metric between two runs, and its verdict (STA-02 to STA-06).

Pure: it receives the per-case values of both runs, already paired (same cases, same order,
repetitions averaged), and returns numbers. Reading `run.json` files is `magistrate.compare`.

Every effect is `head - base` in the units of the metric. "Better" follows the direction of
the metric: a negative delta is an improvement for a `lower_is_better` metric.
"""

from dataclasses import dataclass
from typing import Literal

import numpy as np
from numpy.typing import ArrayLike

from magistrate.stats.intervals import Interval, bca_mean_interval_with_p
from magistrate.stats.mcnemar import PairedCounts, mcnemar_exact_p, newcombe_interval
from magistrate.stats.power import (
    binary_mde,
    binary_required_n,
    continuous_mde,
    continuous_required_n,
)
from magistrate_contracts import Direction, MetricType, StatsConfig

__all__ = [
    "DEFAULT_SEED",
    "Method",
    "MethodError",
    "MetricComparison",
    "Verdict",
    "compare_paired",
    "min_bootstrap_pairs",
    "seed_of",
]

Verdict = Literal["improved", "regressed", "inconclusive"]
Method = Literal["mcnemar", "paired_bootstrap"]

DEFAULT_SEED = 0
"""Seed used when the suite sets none: every resampling is reproducible (STA-06)."""

_MIN_PAIRS = 2


def min_bootstrap_pairs(confidence: float) -> int:
    """Fewest pairs for which the bootstrap may give a verdict.

    The smallest n at which an exact sign test with every difference on the same side would
    reject (6 at 95%): below it, a point or very narrow interval is not evidence.
    """
    n = _MIN_PAIRS
    while 2 * 0.5**n >= 1 - confidence:
        n += 1
    return n


class MethodError(ValueError):
    """The configured method cannot be applied to the values of this metric."""


@dataclass(frozen=True, slots=True)
class MetricComparison:
    """The comparison of one metric. `ci` and `p_value` are absent below two pairs."""

    method: Method
    n: int
    base_mean: float | None
    head_mean: float | None
    delta: float | None
    ci: Interval | None
    confidence: float
    p_value: float | None
    verdict: Verdict
    mde: float | None
    required_n: int | None
    min_effect: float
    counts: PairedCounts | None = None


def seed_of(config: StatsConfig) -> int:
    return DEFAULT_SEED if config.seed is None else config.seed


def _is_zero_one(values: np.ndarray) -> bool:
    return bool(np.all((values == 0) | (values == 1)))


def _choose(metric_type: MetricType, base: np.ndarray, head: np.ndarray, configured: str) -> Method:
    zero_one = _is_zero_one(base) and _is_zero_one(head)
    if configured == "paired_bootstrap" or metric_type != "binary":
        return "paired_bootstrap"
    if zero_one:
        return "mcnemar"
    if configured == "mcnemar":
        msg = (
            "McNemar needs one 0/1 value per case, but some cases average repetitions "
            "that disagree; use `method: auto` to compare them by bootstrap"
        )
        raise MethodError(msg)
    # Repetitions that disagree: the case value is a proportion, compared by cluster bootstrap.
    return "paired_bootstrap"


def _verdict(
    delta: float,
    ci: Interval,
    direction: Direction,
    min_effect: float,
    *,
    significant: bool,
) -> Verdict:
    sign = 1.0 if direction == "higher_is_better" else -1.0
    gain = sign * delta
    worst, best = sorted((sign * ci.low, sign * ci.high))
    if not significant or abs(gain) < min_effect:
        return "inconclusive"
    if best < 0:
        return "regressed"
    if worst > 0:
        return "improved"
    return "inconclusive"


def compare_paired(
    base: ArrayLike,
    head: ArrayLike,
    *,
    metric_type: MetricType,
    direction: Direction,
    config: StatsConfig,
) -> MetricComparison:
    """Compare paired case values; `base[i]` and `head[i]` belong to the same case.

    The verdict is `regressed` (or `improved`) only when the whole interval of the difference
    is on the bad (good) side and the point effect is at least `min_effect` (STA-04). For
    McNemar the exact test must also reject at the same level, so the p-value shown never
    contradicts the verdict.
    """
    base_values = np.asarray(base, dtype=np.float64)
    head_values = np.asarray(head, dtype=np.float64)
    if base_values.shape != head_values.shape or base_values.ndim != 1:
        msg = "base and head must be one-dimensional arrays of the same length"
        raise ValueError(msg)
    n = int(base_values.size)
    confidence = config.confidence
    min_effect = float(config.min_effect)
    method = _choose(metric_type, base_values, head_values, config.method)
    if n < _MIN_PAIRS:
        return MetricComparison(
            method=method,
            n=n,
            base_mean=float(base_values.mean()) if n else None,
            head_mean=float(head_values.mean()) if n else None,
            delta=float((head_values - base_values).mean()) if n else None,
            ci=None,
            confidence=confidence,
            p_value=None,
            verdict="inconclusive",
            mde=None,
            required_n=None,
            min_effect=min_effect,
        )
    differences = head_values - base_values
    delta = float(differences.mean())
    counts = None
    if method == "mcnemar":
        base_bits, head_bits = base_values == 1, head_values == 1
        counts = PairedCounts(
            both=int(np.count_nonzero(base_bits & head_bits)),
            base_only=int(np.count_nonzero(base_bits & ~head_bits)),
            head_only=int(np.count_nonzero(~base_bits & head_bits)),
            neither=int(np.count_nonzero(~base_bits & ~head_bits)),
        )
        ci = newcombe_interval(counts, confidence)
        exact_p = mcnemar_exact_p(counts)
        p_value: float | None = exact_p
        significant = exact_p < 1 - confidence
        noise = 2 * min(counts.base_only, counts.head_only) / n
        mde = binary_mde(n, noise, confidence)
        required_n = binary_required_n(min_effect, noise, confidence)
    else:
        rng = np.random.default_rng(seed_of(config))
        ci, p_value = bca_mean_interval_with_p(
            differences, confidence=confidence, resamples=config.resamples, rng=rng
        )
        significant = n >= min_bootstrap_pairs(confidence)
        sd = float(differences.std(ddof=1))
        mde = continuous_mde(n, sd, confidence)
        required_n = continuous_required_n(min_effect, sd, confidence)
    return MetricComparison(
        method=method,
        n=n,
        base_mean=float(base_values.mean()),
        head_mean=float(head_values.mean()),
        delta=delta,
        ci=ci,
        confidence=confidence,
        p_value=p_value,
        verdict=_verdict(delta, ci, direction, min_effect, significant=significant),
        mde=mde,
        required_n=required_n,
        min_effect=min_effect,
        counts=counts,
    )
