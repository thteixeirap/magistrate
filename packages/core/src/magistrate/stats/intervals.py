"""Confidence intervals: Wilson for a proportion, BCa bootstrap for a mean (STA-01, STA-03).

Pure: arrays in, numbers out. Every resampling takes a `numpy.random.Generator`, so the caller
fixes the seed (STA-06).
"""

import math
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray
from scipy.stats import norm

__all__ = ["Interval", "bca_mean_interval", "bca_mean_interval_with_p", "wilson_interval"]

# Bootstrap replicates are drawn in blocks of at most this many indices, so memory stays flat
# whatever the number of cases.
_BLOCK_CELLS = 2_000_000
_P_TOLERANCE = 1e-6


@dataclass(frozen=True, slots=True)
class Interval:
    low: float
    high: float


def wilson_interval(successes: int, n: int, confidence: float) -> Interval:
    """Wilson score interval for a binomial proportion; `n` must be positive."""
    if n <= 0:
        msg = "the Wilson interval needs at least one trial"
        raise ValueError(msg)
    z = float(norm.ppf(0.5 + confidence / 2))
    p = successes / n
    denominator = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denominator
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denominator
    return Interval(max(0.0, centre - half), min(1.0, centre + half))


def _bootstrap_means(
    values: NDArray[np.float64], resamples: int, rng: np.random.Generator
) -> NDArray[np.float64]:
    n = values.size
    rows = max(1, _BLOCK_CELLS // n)
    blocks = []
    remaining = resamples
    while remaining > 0:
        size = min(rows, remaining)
        indices = rng.integers(0, n, size=(size, n))
        blocks.append(values[indices].mean(axis=1))
        remaining -= size
    return np.concatenate(blocks)


def _acceleration(values: NDArray[np.float64]) -> float:
    """Jackknife estimate of the BCa acceleration for the mean."""
    n = values.size
    jackknife = (values.sum() - values) / (n - 1)
    deviations = jackknife.mean() - jackknife
    denominator = 6 * float(np.sum(deviations**2)) ** 1.5
    if denominator == 0:
        return 0.0
    return float(np.sum(deviations**3) / denominator)


@dataclass(frozen=True, slots=True)
class _BcaParts:
    """What the BCa interval needs at any level: the replicates, the bias and the acceleration."""

    estimate: float
    means: NDArray[np.float64]
    z0: float
    acceleration: float


def _bca_parts(values: NDArray[np.float64], resamples: int, rng: np.random.Generator) -> _BcaParts:
    estimate = float(values.mean())
    means = _bootstrap_means(values, resamples, rng)
    ties = 0.5 * np.count_nonzero(means == estimate)
    below = float(np.count_nonzero(means < estimate) + ties) / resamples
    # Keep the bias correction finite when every replicate falls on one side.
    below = min(max(below, 1 / (resamples + 1)), resamples / (resamples + 1))
    return _BcaParts(estimate, means, float(norm.ppf(below)), _acceleration(values))


def _bca_interval(parts: _BcaParts, confidence: float) -> Interval:
    alpha = 1 - confidence
    levels = []
    for z_alpha in (float(norm.ppf(alpha / 2)), float(norm.ppf(1 - alpha / 2))):
        shifted = parts.z0 + z_alpha
        levels.append(float(norm.cdf(parts.z0 + shifted / (1 - parts.acceleration * shifted))))
    low, high = np.quantile(parts.means, levels)
    return Interval(min(float(low), parts.estimate), max(float(high), parts.estimate))


def _excludes_zero(interval: Interval) -> bool:
    return interval.low > 0 or interval.high < 0


def _bca_p_value(parts: _BcaParts) -> float:
    """Smallest alpha at which the BCa interval of the same replicates excludes zero (D4)."""
    if not _excludes_zero(_bca_interval(parts, 0.0)):
        return 1.0
    low, high = 0.0, 1.0  # the interval at alpha = high excludes zero; at alpha = low it does not
    while high - low > _P_TOLERANCE:
        middle = (low + high) / 2
        if _excludes_zero(_bca_interval(parts, 1 - middle)):
            high = middle
        else:
            low = middle
    return high


def _sign_test_p(difference: float, n: int) -> float:
    return 1.0 if difference == 0 else min(1.0, 2 * 0.5**n)


def bca_mean_interval_with_p(
    values: NDArray[np.float64], *, confidence: float, resamples: int, rng: np.random.Generator
) -> tuple[Interval, float]:
    """The BCa interval of `bca_mean_interval` and its two-sided p-value for a zero mean.

    The p-value inverts the interval: the smallest alpha at which the BCa interval, with the
    same replicates, excludes zero (1 when no level does). It draws nothing after the interval,
    so the interval is the one `bca_mean_interval` gives with the same generator. Constant
    values give the exact sign test.
    """
    if values.size < 2:
        msg = "the bootstrap interval needs at least two cases"
        raise ValueError(msg)
    estimate = float(values.mean())
    if float(values.min()) == float(values.max()):
        return Interval(estimate, estimate), _sign_test_p(estimate, int(values.size))
    parts = _bca_parts(values, resamples, rng)
    return _bca_interval(parts, confidence), _bca_p_value(parts)


def bca_mean_interval(
    values: NDArray[np.float64], *, confidence: float, resamples: int, rng: np.random.Generator
) -> Interval:
    """Bias-corrected and accelerated bootstrap interval for the mean of `values`.

    Each value is one cluster (a case, its repetitions already averaged): resampling them is
    the cluster bootstrap of STA-03. Needs at least two values; constant values give a point.
    """
    if values.size < 2:
        msg = "the bootstrap interval needs at least two cases"
        raise ValueError(msg)
    estimate = float(values.mean())
    if float(values.min()) == float(values.max()):
        return Interval(estimate, estimate)
    return _bca_interval(_bca_parts(values, resamples, rng), confidence)
