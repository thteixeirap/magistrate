"""Sign-flip randomization test for the mean of paired differences (STA-07, ADR-0017).

Pure: arrays in, a p-value out. Under the null of an A/A the paired differences are symmetric
around zero, so flipping their signs at random is exact; the p-value does not lean on the
shape of the differences, unlike an interval inverted from the bootstrap.
"""

import numpy as np
from numpy.typing import NDArray

__all__ = ["sign_flip_p_value"]

# Sign flips are drawn in blocks of at most this many cells, so memory stays flat whatever
# the number of cases (as in `intervals._bootstrap_means`).
_BLOCK_CELLS = 2_000_000
_TOLERANCE = 1e-12


def sign_flip_p_value(
    differences: NDArray[np.float64], *, resamples: int, rng: np.random.Generator
) -> float:
    """Two-sided p-value `(1 + c) / (B + 1)` for a zero mean of `differences`.

    `c` counts the `B = resamples` random sign flips whose mean, in absolute value, is at least
    the observed one. All-zero differences give 1.
    """
    values = np.asarray(differences, dtype=np.float64)
    if values.size == 0 or not np.any(values):
        return 1.0
    n = values.size
    observed = abs(float(values.mean()))
    # Tolerance against float noise on ties between a flipped sum and the observed one.
    threshold = observed - _TOLERANCE * max(1.0, observed)
    rows = max(1, _BLOCK_CELLS // n)
    count = 0
    remaining = resamples
    while remaining > 0:
        size = min(rows, remaining)
        signs = rng.integers(0, 2, size=(size, n)) * 2 - 1
        means = np.abs((signs * values).mean(axis=1))
        count += int(np.count_nonzero(means >= threshold))
        remaining -= size
    return (1 + count) / (resamples + 1)
