"""Per-metric aggregates of a run: `n`, `mean` and the confidence interval (design D9, STA-01).

Pure: computed only from the `CaseResult`s, so a stored `run.json` aggregates the same way.
Repetitions of a case are averaged first, so a case run 3 times weighs as much as a case run
once; `n` counts cases, not pairs, and the interval resamples cases (STA-03).
"""

import math
from collections.abc import Iterable, Mapping, Sequence

from magistrate.stats.summary import mean_interval
from magistrate_contracts import Aggregate, CaseResult, ConfidenceInterval, MetricType, StatsConfig

__all__ = ["aggregate", "case_means"]


def _mean(values: Sequence[float]) -> float:
    mean = math.fsum(values) / len(values)
    # `fsum` is correctly rounded, the division is not: keep the mean inside its range.
    return min(max(mean, min(values)), max(values))


def case_means(results: Iterable[CaseResult], name: str) -> dict[str, float]:
    """Mean of the non-null scores of `name` per case; cases without any are left out."""
    by_case: dict[str, list[float]] = {}
    for result in results:
        score = result.scores.get(name)
        if score is not None:
            by_case.setdefault(result.case_id, []).append(score)
    return {case_id: _mean(scores) for case_id, scores in by_case.items()}


def aggregate(
    results: Sequence[CaseResult],
    names: Iterable[str],
    *,
    stats: StatsConfig | None = None,
    types: Mapping[str, MetricType] | None = None,
) -> dict[str, Aggregate]:
    """One `Aggregate` per metric name, in the order given.

    With `stats`, each aggregate also gets its confidence interval; `types` (by name, default
    `continuous`) picks the interval.
    """
    aggregates = {}
    for name in names:
        means = list(case_means(results, name).values())
        if not means:
            aggregates[name] = Aggregate(n=0, mean=None)
            continue
        mean = _mean(means)
        ci = None
        if stats is not None:
            metric_type = (types or {}).get(name, "continuous")
            interval = mean_interval(means, metric_type, stats)
            if interval is not None:
                ci = ConfidenceInterval(
                    low=min(interval.low, mean),
                    high=max(interval.high, mean),
                    level=stats.confidence,
                )
        aggregates[name] = Aggregate(n=len(means), mean=mean, ci=ci)
    return aggregates
