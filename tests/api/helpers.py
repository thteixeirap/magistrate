"""Run artifacts for the store and API tests (no network, no LLM)."""

import random
from datetime import UTC, datetime, timedelta
from pathlib import Path

from magistrate.runner.ulid import new_ulid
from magistrate.runs import write_run
from magistrate_contracts import (
    Aggregate,
    CaseOutcome,
    CaseResult,
    GitInfo,
    InfraError,
    MetricDefinition,
    RunArtifact,
    Totals,
    TraceRef,
    Usage,
)

T0 = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)
HASH_A = "sha256:" + "a" * 64
HASH_B = "sha256:" + "b" * 64
CONFIG_HASH = "sha256:" + "c" * 64


def ulid(index: int) -> str:
    """Increasing ULIDs: `ulid(1) < ulid(2)`."""
    return new_ulid(T0 + timedelta(minutes=index), random.Random(index))


def definition(*, critical: bool = True) -> MetricDefinition:
    return MetricDefinition.model_validate(
        {
            "kind": "builtin.field",
            "type": "continuous",
            "direction": "higher_is_better",
            "critical": critical,
        }
    )


def make_run(
    index: int,
    scores: dict[str, float] | None = None,
    *,
    suite: str = "demo",
    dataset_hash: str = HASH_A,
    repetitions: int = 1,
    output: object = "ok",
    pr: int | None = None,
    latencies: list[float] | None = None,
    trace_url: str | None = None,
) -> RunArtifact:
    """A run `index` minutes after `T0`, one case per entry of `scores` (default 3 cases)."""
    scores = scores if scores is not None else {"a": 1.0, "b": 0.5, "c": 0.0}
    cases = [
        CaseResult(
            case_id=case_id,
            repetition=repetition,
            outcome=CaseOutcome(
                output=output,  # type: ignore[arg-type]
                usage=Usage(cost_usd=0.01),
                trace_ref=TraceRef(
                    system="chronicle",
                    id=f"{case_id}-{repetition}",
                    url=None if trace_url is None else f"{trace_url}/{case_id}-{repetition}",
                ),
            ),
            scores={"m": score},
            latency_ms=10.0 if latencies is None else latencies[position],
        )
        for position, (case_id, score, repetition) in enumerate(
            (case_id, score, repetition)
            for case_id, score in scores.items()
            for repetition in range(repetitions)
        )
    ]
    values = list(scores.values())
    return RunArtifact(
        run_id=ulid(index),
        created_at=T0 + timedelta(minutes=index),
        suite=suite,
        mode="live",  # type: ignore[arg-type]
        git=GitInfo(commit="abc123", branch="main", pr=pr),
        config_hash=CONFIG_HASH,
        dataset_hash=dataset_hash,
        target_version="1.2.3",
        metrics={"m": definition()},
        cases=cases,
        aggregates={"m": Aggregate(n=len(values), mean=sum(values) / len(values))},
        totals=Totals(cost_usd=0.03 * repetitions, duration_s=1.5, error_rate=0.0),
    )


def with_infra_error(run: RunArtifact) -> RunArtifact:
    broken = run.cases[0].model_copy(
        update={
            "outcome": None,
            "infra_error": InfraError(detail="boom", attempts=1, kind="timeout"),
        }
    )
    return run.model_copy(update={"cases": [broken, *run.cases[1:]]})


def save(artifacts: Path, run: RunArtifact) -> Path:
    path = artifacts / run.run_id / "run.json"
    write_run(path, run)
    return path
