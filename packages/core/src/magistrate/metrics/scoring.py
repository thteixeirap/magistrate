"""Scoring the pairs of a run after they all ran (design D9, ADR-0005).

Pairs are scored in (`case_id`, `repetition`) order and metrics in config order, one at a
time: the scores of a pair depend only on that pair. A pair without an outcome (infrastructure
error) gets `None` in every metric and no error. An exception in a scorer, or a value its type
does not allow, makes that score `None` and is recorded in `score_errors`; cancellation and
other `BaseException`s propagate.
"""

import inspect
from collections.abc import Mapping, Sequence

from magistrate.metrics.base import Sample
from magistrate.metrics.resolve import ResolvedMetric
from magistrate.metrics.values import check
from magistrate_contracts import Case, CaseResult

__all__ = ["MAX_ERROR_LENGTH", "score_results"]

MAX_ERROR_LENGTH = 200


def _error_message(exc: Exception) -> str:
    detail = str(exc)
    message = f"{type(exc).__name__}: {detail}" if detail else type(exc).__name__
    return message if len(message) <= MAX_ERROR_LENGTH else message[: MAX_ERROR_LENGTH - 1] + "…"


async def _score(metric: ResolvedMetric, sample: Sample) -> float | None:
    value: object = metric.scorer.score(sample)
    if inspect.isawaitable(value):
        value = await value
    return check(value, metric.definition.type)


async def score_result(
    result: CaseResult, case: Case, metrics: Sequence[ResolvedMetric]
) -> CaseResult:
    """`result` with `scores` and `score_errors` for every metric."""
    scores: dict[str, float | None] = {}
    errors: dict[str, str] = {}
    if result.outcome is None:
        return result.model_copy(update={"scores": dict.fromkeys(m.name for m in metrics)})
    sample = Sample(
        case=case,
        outcome=result.outcome,
        latency_ms=result.latency_ms,
        repetition=result.repetition,
    )
    for metric in metrics:
        try:
            scores[metric.name] = await _score(metric, sample)
        except Exception as exc:
            scores[metric.name] = None
            errors[metric.name] = _error_message(exc)
    return result.model_copy(update={"scores": scores, "score_errors": errors})


async def score_results(
    results: Sequence[CaseResult],
    cases: Mapping[str, Case],
    metrics: Sequence[ResolvedMetric],
) -> list[CaseResult]:
    """Score every result, sorted by (`case_id`, `repetition`); `cases` maps id to case."""
    ordered = sorted(results, key=lambda result: (result.case_id, result.repetition))
    return [await score_result(result, cases[result.case_id], metrics) for result in ordered]
