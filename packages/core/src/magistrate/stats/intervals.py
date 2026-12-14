"""Confidence intervals: Wilson for a proportion, BCa bootstrap for a mean (STA-01, STA-03).

Pure: arrays in, numbers out. Every resampling takes a `numpy.random.Generator`, so the caller
fixes the seed (STA-06).
"""

import math
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray
from scipy.stats import norm

__all__ = ["Interval", "bca_mean_interval", "wilson_interval"]

# Bootstrap replicates are drawn in blocks of at most this many indices, so memory stays flat
# whatever the number of cases.
_BLOCK_CELLS = 2_000_000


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
    means = _bootstrap_means(values, resamples, rng)
    ties = 0.5 * np.count_nonzero(means == estimate)
    below = float(np.count_nonzero(means < estimate) + ties) / resamples
    # Keep the bias correction finite when every replicate falls on one side.
    below = min(max(below, 1 / (resamples + 1)), resamples / (resamples + 1))
    z0 = float(norm.ppf(below))
    acceleration = _acceleration(values)
    alpha = 1 - confidence
    levels = []
    for z_alpha in (float(norm.ppf(alpha / 2)), float(norm.ppf(1 - alpha / 2))):
        shifted = z0 + z_alpha
        levels.append(float(norm.cdf(z0 + shifted / (1 - acceleration * shifted))))
    low, high = np.quantile(means, levels)
    return Interval(min(float(low), estimate), max(float(high), estimate))
