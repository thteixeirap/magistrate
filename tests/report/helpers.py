"""Runs with outcomes, trace refs and errors, for the report tests."""

from magistrate_contracts import (
    Aggregate,
    CaseError,
    CaseOutcome,
    CaseResult,
    InfraError,
    RunArtifact,
    ScoreDetail,
    Totals,
    TraceRef,
)
from tests.stats.runs import HASH, definition

RUN_ID = "01M8EM30PKJ6Q6ADRG6YM7K93F"


def case(
    case_id: str,
    *,
    score: float | None = 1.0,
    trace: TraceRef | None = None,
    error: CaseError | None = None,
    infra: str | None = None,
    score_error: str | None = None,
    rationale: str | None = None,
    repetition: int = 0,
) -> CaseResult:
    return CaseResult(
        case_id=case_id,
        repetition=repetition,
        outcome=None if infra else CaseOutcome(output="x", trace_ref=trace, error=error),
        scores={"m": None if score_error else score},
        score_errors={"m": score_error} if score_error else {},
        score_details={"m": ScoreDetail(rationale=rationale)} if rationale else {},
        latency_ms=12.4,
        infra_error=InfraError(detail=infra, attempts=2, kind="timeout") if infra else None,
    )


def make(cases: list[CaseResult], run_id: str = RUN_ID, suite: str = "demo") -> RunArtifact:
    return RunArtifact(
        run_id=run_id,
        created_at="2026-11-27T00:00:00Z",  # type: ignore[arg-type]
        suite=suite,
        mode="live",  # type: ignore[arg-type]
        config_hash=HASH,
        dataset_hash=HASH,
        metrics={"m": definition("binary", critical=True)},
        cases=cases,
        aggregates={"m": Aggregate(n=len(cases), mean=0.5)},
        totals=Totals(cost_usd=0.5, duration_s=3.2, error_rate=0.1),
    )


def chronicle(task: str, url: str | None = "http://localhost:3000/tasks/task_01") -> TraceRef:
    return TraceRef.model_validate({"system": "chronicle", "id": task, "url": url})
