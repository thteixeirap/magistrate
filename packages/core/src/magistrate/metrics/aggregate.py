"""Per-metric aggregates of a run: `n` and `mean` (design D9, ADR-0005).

Pure: computed only from the `CaseResult`s, so a stored `run.json` aggregates the same way.
Repetitions of a case are averaged first, so a case run 3 times weighs as much as a case run
once; `n` counts cases, not pairs. The confidence interval comes with the statistics (change 6).
"""

import math
from collections.abc import Iterable, Sequence

from magistrate_contracts import Aggregate, CaseResult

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


def aggregate(results: Sequence[CaseResult], names: Iterable[str]) -> dict[str, Aggregate]:
    """One `Aggregate` per metric name, in the order given."""
    aggregates = {}
    for name in names:
        means = list(case_means(results, name).values())
        if not means:
            aggregates[name] = Aggregate(n=0, mean=None)
            continue
        aggregates[name] = Aggregate(n=len(means), mean=_mean(means))
    return aggregates
