"""Minimum detectable effect and required number of cases (STA-05).

Both answer the same question from opposite ends, at a two-sided level `1 - confidence` and
the fixed power of `POWER`: "how large an effect would this comparison catch?" and "how many
cases would it take to catch `min_effect`?". The variance comes from the observed pairs.

- Paired binary metrics use the exact power of McNemar's test. The pairs that flip at random
  (`noise`, the symmetric part of the discordant pairs, `2 * min(b, c) / n`) split evenly
  between both directions; an effect `d` adds `d * n` pairs flipping the bad way. With no
  random flip the MDE is what a perfectly clean regression would need, never zero.
- Continuous and ordinal metrics use the paired t approximation on the case differences.
"""

import math
from functools import lru_cache

import numpy as np
from scipy.stats import binom, norm
from scipy.stats import t as student_t

__all__ = [
    "POWER",
    "binary_mde",
    "binary_power",
    "binary_required_n",
    "continuous_mde",
    "continuous_power",
    "continuous_required_n",
]

POWER = 0.8
_EXACT_UP_TO = 20_000
"""Above this many cases the normal approximation of McNemar's power is used (Connor, 1987)."""
_MAX_CASES = 100_000_000
_BISECTIONS = 24


def _z(confidence: float, power: float) -> tuple[float, float]:
    return float(norm.ppf(0.5 + confidence / 2)), float(norm.ppf(power))


def _connor_n(effect: float, noise: float, confidence: float, power: float) -> float:
    z_alpha, z_beta = _z(confidence, power)
    psi = noise + effect
    if effect <= 0:
        return math.inf
    root = z_alpha * math.sqrt(psi) + z_beta * math.sqrt(max(0.0, psi - effect * effect))
    return root * root / (effect * effect)


@lru_cache(maxsize=64)
def _critical_counts(n: int, confidence: float) -> tuple[np.ndarray, np.ndarray]:
    """For each number of discordant pairs, the largest good-way count that still rejects."""
    discordant = np.arange(n + 1)
    # 2 * cdf < alpha, so the largest count below the alpha / 2 quantile.
    critical = np.asarray(binom.ppf((1 - confidence) / 2, discordant, 0.5) - 1, dtype=np.float64)
    discordant.flags.writeable = False  # cached: shared between calls
    critical.flags.writeable = False
    return discordant, critical


def binary_power(n: int, effect: float, noise: float, confidence: float) -> float:
    """Probability that the exact McNemar test flags a regression of `effect` with `n` pairs."""
    if noise + effect > 1 or n <= 0:
        # No paired table has more bad-way flips than pairs: the effect is not detectable.
        return 0.0
    discordance = noise + effect
    if discordance <= 0:
        return 0.0
    if n > _EXACT_UP_TO:
        # Normal approximation of Connor (1987), the inverse of `_connor_n`.
        z_alpha, _ = _z(confidence, POWER)
        spread = math.sqrt(max(discordance - effect * effect, 1e-12))
        return float(norm.cdf((math.sqrt(n) * effect - z_alpha * math.sqrt(discordance)) / spread))
    bad_share = (noise / 2 + effect) / discordance
    discordant, critical = _critical_counts(n, confidence)
    reject = binom.cdf(critical, discordant, 1 - bad_share)
    return float(np.sum(binom.pmf(discordant, n, discordance) * reject))


def binary_mde(n: int, noise: float, confidence: float, power: float = POWER) -> float:
    """Smallest difference in proportion detected with `power` by `n` pairs; at most 1."""
    ceiling = 1.0 - noise
    if ceiling <= 0:
        return 1.0
    if n > _EXACT_UP_TO:
        low, high = 0.0, ceiling
        for _ in range(_BISECTIONS):
            middle = (low + high) / 2
            if _connor_n(middle, noise, confidence, power) > n:
                low = middle
            else:
                high = middle
        return high
    if binary_power(n, ceiling, noise, confidence) < power:
        return 1.0
    low, high = 0.0, ceiling
    for _ in range(_BISECTIONS):
        middle = (low + high) / 2
        if binary_power(n, middle, noise, confidence) < power:
            low = middle
        else:
            high = middle
    return high


def binary_required_n(
    effect: float, noise: float, confidence: float, power: float = POWER
) -> int | None:
    """Pairs needed to detect `effect` with `power`; `None` when it cannot be planned.

    Zero effect is never detectable, and neither is an effect larger than the proportion left
    once the random flips are counted.
    """
    if effect <= 0 or noise + effect > 1:
        return None
    estimate = max(2, math.ceil(_connor_n(effect, noise, confidence, power)))
    if estimate > _EXACT_UP_TO:
        return min(estimate, _MAX_CASES)
    # Exact power is not monotonic in n (the test is discrete): take the first n that reaches
    # it after a power-of-two search.
    high = estimate
    while binary_power(high, effect, noise, confidence) < power:
        high *= 2
        if high > _EXACT_UP_TO:
            return estimate
    low = 1
    while high - low > 1:
        middle = (low + high) // 2
        if binary_power(middle, effect, noise, confidence) < power:
            low = middle
        else:
            high = middle
    return max(2, high)


def _t_sum(n: int, confidence: float, power: float) -> float:
    degrees = n - 1
    return float(student_t.ppf(0.5 + confidence / 2, degrees)) + float(
        student_t.ppf(power, degrees)
    )


def continuous_mde(n: int, sd: float, confidence: float, power: float = POWER) -> float:
    """Smallest mean paired difference detectable with `n >= 2` cases of spread `sd`."""
    return _t_sum(n, confidence, power) * sd / math.sqrt(n)


def continuous_power(n: int, effect: float, sd: float, confidence: float) -> float:
    """Power of the paired t approximation to detect `effect` with `n >= 2` cases of spread `sd`.

    The inverse of `continuous_mde`: `T_{n-1}(sqrt(n) * d / sd - t_{1-alpha/2, n-1})`.
    """
    if n < 2 or effect <= 0:
        return 0.0
    if sd == 0:
        return 1.0
    degrees = n - 1
    critical = float(student_t.ppf(0.5 + confidence / 2, degrees))
    return float(student_t.cdf(math.sqrt(n) * effect / sd - critical, degrees))


def continuous_required_n(
    effect: float, sd: float, confidence: float, power: float = POWER
) -> int | None:
    """Cases needed to detect `effect` with difference spread `sd`; `None` for zero effect."""
    if effect <= 0:
        return None
    if sd == 0:
        return 2
    z_alpha, z_beta = _z(confidence, power)
    n = max(2, math.ceil(((z_alpha + z_beta) * sd / effect) ** 2))
    if n > _MAX_CASES:
        return _MAX_CASES
    while continuous_mde(n, sd, confidence, power) > effect:
        n += 1
    return n
