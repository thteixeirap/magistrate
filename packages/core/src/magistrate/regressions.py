"""The cases that regressed the most between two runs, with the diff of their output (RPT-05).

Pure: computed only from the two `RunArtifact`s and the `RunComparison` that says which metrics
can be compared. Per metric, the per-case mean over repetitions is compared; the worsening is
directional (`direction`) and normalized by the range of the metric's per-case values in both
runs, so a cost in USD never drowns a score between 0 and 1.
"""

import difflib
import json
from collections.abc import Sequence
from dataclasses import dataclass

from magistrate.compare import RunComparison
from magistrate.metrics.aggregate import case_means
from magistrate_contracts import CaseResult, RunArtifact, TraceRef

__all__ = [
    "DIFF_MAX_LINES",
    "MetricDelta",
    "RegressedCase",
    "RegressionList",
    "top_regressions",
]

DIFF_MAX_LINES = 60
_CONTEXT_LINES = 2


@dataclass(frozen=True, slots=True)
class MetricDelta:
    name: str
    critical: bool
    base: float
    head: float | None
    """`None` when the case has no score in the head (infrastructure or agent error)."""
    worsening: float
    """Directional change normalized by the range; negative means the case got worse."""

    @property
    def delta(self) -> float | None:
        return None if self.head is None else self.head - self.base


@dataclass(frozen=True, slots=True)
class RegressedCase:
    case_id: str
    deltas: tuple[MetricDelta, ...]
    """Every metric whose case mean changed or was lost, in comparison order."""
    base_trace: TraceRef | None
    head_trace: TraceRef | None
    diff: tuple[str, ...]
    """Unified diff of the output, at most `DIFF_MAX_LINES` lines."""
    diff_cut: int
    """Diff lines left out."""
    critical_score: float
    other_score: float


@dataclass(frozen=True, slots=True)
class RegressionList:
    cases: tuple[RegressedCase, ...]
    total: int
    """Cases that got worse, whether listed or not."""


def _first_with_outcome(results: Sequence[CaseResult]) -> CaseResult | None:
    return next(
        (r for r in sorted(results, key=lambda r: r.repetition) if r.outcome is not None), None
    )


def _output_text(results: Sequence[CaseResult]) -> tuple[str, TraceRef | None]:
    chosen = _first_with_outcome(results)
    if chosen is not None and chosen.outcome is not None:
        text = json.dumps(chosen.outcome.output, indent=2, sort_keys=True, ensure_ascii=False)
        return text, chosen.outcome.trace_ref
    errors = [r for r in sorted(results, key=lambda r: r.repetition) if r.infra_error is not None]
    if errors and errors[0].infra_error is not None:
        error = errors[0].infra_error
        return f"infrastructure error ({error.kind or 'unknown'}): {error.detail}", None
    return "no outcome", None


def _diff(
    case_id: str, base: Sequence[CaseResult], head: Sequence[CaseResult]
) -> tuple[tuple[str, ...], int, TraceRef | None, TraceRef | None]:
    base_text, base_trace = _output_text(base)
    head_text, head_trace = _output_text(head)
    lines = list(
        difflib.unified_diff(
            base_text.splitlines(),
            head_text.splitlines(),
            fromfile=f"base/{case_id}",
            tofile=f"head/{case_id}",
            n=_CONTEXT_LINES,
            lineterm="",
        )
    )
    return (
        tuple(lines[:DIFF_MAX_LINES]),
        max(0, len(lines) - DIFF_MAX_LINES),
        base_trace,
        head_trace,
    )


def top_regressions(
    base: RunArtifact, head: RunArtifact, comparison: RunComparison, *, limit: int = 5
) -> RegressionList:
    """The `limit` worst cases (critical metrics first) and how many cases got worse."""
    head_by_case = _group(head)
    per_metric = []
    for result in comparison.metrics:
        if result.comparison is None or result.direction is None:
            continue
        base_values = case_means(base.cases, result.name)
        head_values = case_means(head.cases, result.name)
        shared = sorted(base_values.keys() & head_values.keys())
        values = [v for case in shared for v in (base_values[case], head_values[case])]
        spread = max(values) - min(values) if values else 0.0
        # scored in base, present in head but with no score there: the worst regression
        lost = sorted(
            case for case in base_values.keys() - head_values.keys() if case in head_by_case
        )
        if spread == 0 and not lost:
            continue
        per_metric.append((result, base_values, head_values, shared, spread, lost))

    deltas: dict[str, list[MetricDelta]] = {}
    for result, base_values, head_values, shared, spread, lost in per_metric:
        sign = 1.0 if result.direction == "higher_is_better" else -1.0
        for case_id in lost:
            deltas.setdefault(case_id, []).append(
                MetricDelta(
                    name=result.name,
                    critical=result.critical,
                    base=base_values[case_id],
                    head=None,
                    worsening=-1.0,
                )
            )
        for case_id in shared if spread else ():
            raw = head_values[case_id] - base_values[case_id]
            if raw == 0:
                continue
            deltas.setdefault(case_id, []).append(
                MetricDelta(
                    name=result.name,
                    critical=result.critical,
                    base=base_values[case_id],
                    head=head_values[case_id],
                    worsening=raw * sign / spread,
                )
            )

    ranked = []
    for case_id, items in deltas.items():
        if not any(item.worsening < 0 for item in items):
            continue
        critical = sum(i.worsening for i in items if i.critical and i.worsening < 0)
        other = sum(i.worsening for i in items if not i.critical and i.worsening < 0)
        ranked.append((critical, other, case_id, items))
    ranked.sort(key=lambda entry: entry[:3])

    base_by_case = _group(base)
    cases = []
    for critical, other, case_id, items in ranked[: max(0, limit)]:
        diff, cut, base_trace, head_trace = _diff(
            case_id, base_by_case.get(case_id, []), head_by_case.get(case_id, [])
        )
        cases.append(
            RegressedCase(
                case_id=case_id,
                deltas=tuple(items),
                base_trace=base_trace,
                head_trace=head_trace,
                diff=diff,
                diff_cut=cut,
                critical_score=critical,
                other_score=other,
            )
        )
    return RegressionList(cases=tuple(cases), total=len(ranked))


def _group(run: RunArtifact) -> dict[str, list[CaseResult]]:
    grouped: dict[str, list[CaseResult]] = {}
    for result in run.cases:
        grouped.setdefault(result.case_id, []).append(result)
    return grouped
