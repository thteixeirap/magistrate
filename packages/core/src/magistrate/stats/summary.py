"""Confidence interval of the mean of one metric in one run (STA-01)."""

import numpy as np
from numpy.typing import ArrayLike

from magistrate.stats.compare import seed_of
from magistrate.stats.intervals import Interval, bca_mean_interval, wilson_interval
from magistrate_contracts import MetricType, StatsConfig

__all__ = ["mean_interval"]


def mean_interval(
    case_values: ArrayLike, metric_type: MetricType, config: StatsConfig
) -> Interval | None:
    """Interval of the mean over cases, each case already averaged over its repetitions.

    A binary metric whose cases are all 0 or 1 gets the Wilson interval; anything else gets the
    BCa bootstrap over cases (STA-03), seeded from the config (STA-06). `None` when there are
    too few cases: none for Wilson, fewer than two for the bootstrap.
    """
    values = np.asarray(case_values, dtype=np.float64)
    if values.size == 0:
        return None
    if metric_type == "binary" and bool(np.all((values == 0) | (values == 1))):
        return wilson_interval(int(values.sum()), int(values.size), config.confidence)
    if values.size < 2:
        return None
    rng = np.random.default_rng(seed_of(config))
    return bca_mean_interval(
        values, confidence=config.confidence, resamples=config.resamples, rng=rng
    )
