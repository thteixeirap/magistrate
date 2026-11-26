"""Scoring the pairs of a run after they all ran (design D9, ADR-0005; llm-judge D11, D12).

Pairs are scored concurrently, at most `concurrency` at a time, and returned in
(`case_id`, `repetition`) order; the metrics of one pair are scored in config order, one at a
time. The scores of a pair depend only on that pair. A pair without an outcome (infrastructure
error) gets `None` in every metric and no error. An exception in a scorer, or a value its type
does not allow, makes that score `None` and is recorded in `score_errors`; cancellation and
other `BaseException`s propagate. A `Scored` value also writes its rationale and judge call to
`score_details`, only when the value is accepted.
"""

import asyncio
import inspect
from collections.abc import Mapping, Sequence

from magistrate.metrics.base import Sample, Scored
from magistrate.metrics.resolve import ResolvedMetric
from magistrate.metrics.values import check
from magistrate_contracts import Case, CaseResult, ScoreDetail

__all__ = ["MAX_ERROR_LENGTH", "close_scorers", "score_result", "score_results"]

MAX_ERROR_LENGTH = 200


def _error_message(exc: Exception) -> str:
    detail = str(exc)
    message = f"{type(exc).__name__}: {detail}" if detail else type(exc).__name__
    return message if len(message) <= MAX_ERROR_LENGTH else message[: MAX_ERROR_LENGTH - 1] + "…"


async def _score(metric: ResolvedMetric, sample: Sample) -> tuple[float | None, ScoreDetail | None]:
    value: object = metric.scorer.score(sample)
    if inspect.isawaitable(value):
        value = await value
    if not isinstance(value, Scored):
        return check(value, metric.definition.type), None
    score = check(value.value, metric.definition.type)
    if value.rationale is None and value.judge is None:
        return score, None
    return score, ScoreDetail(rationale=value.rationale or None, judge=value.judge)


async def score_result(
    result: CaseResult, case: Case, metrics: Sequence[ResolvedMetric]
) -> CaseResult:
    """`result` with `scores`, `score_errors` and `score_details` for every metric."""
    if result.outcome is None:
        return result.model_copy(update={"scores": dict.fromkeys(m.name for m in metrics)})
    scores: dict[str, float | None] = {}
    errors: dict[str, str] = {}
    details: dict[str, ScoreDetail] = {}
    sample = Sample(
        case=case,
        outcome=result.outcome,
        latency_ms=result.latency_ms,
        repetition=result.repetition,
    )
    for metric in metrics:
        try:
            scores[metric.name], detail = await _score(metric, sample)
        except Exception as exc:
            scores[metric.name] = None
            errors[metric.name] = _error_message(exc)
            continue
        if detail is not None:
            details[metric.name] = detail
    return result.model_copy(
        update={"scores": scores, "score_errors": errors, "score_details": details}
    )


async def score_results(
    results: Sequence[CaseResult],
    cases: Mapping[str, Case],
    metrics: Sequence[ResolvedMetric],
    *,
    concurrency: int = 1,
) -> list[CaseResult]:
    """Score every result, sorted by (`case_id`, `repetition`); `cases` maps id to case."""
    if concurrency < 1:
        msg = f"concurrency must be at least 1, got {concurrency}"
        raise ValueError(msg)
    ordered = sorted(results, key=lambda result: (result.case_id, result.repetition))
    slots = asyncio.Semaphore(concurrency)

    async def one(result: CaseResult) -> CaseResult:
        async with slots:
            return await score_result(result, cases[result.case_id], metrics)

    async with asyncio.TaskGroup() as group:
        tasks = [group.create_task(one(result)) for result in ordered]
    return [task.result() for task in tasks]


async def close_scorers(metrics: Sequence[ResolvedMetric]) -> None:
    """Call the optional `aclose()` of every scorer (a judge's HTTP client, its recordings)."""
    for metric in metrics:
        close = getattr(metric.scorer, "aclose", None)
        if close is not None:
            await close()
