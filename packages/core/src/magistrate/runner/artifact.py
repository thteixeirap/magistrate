"""Building the `RunArtifact` from the pair results (design D10, ADR-0004, ADR-0005)."""

import hashlib
from collections.abc import Iterable, Mapping
from datetime import datetime
from typing import TYPE_CHECKING, Any

from magistrate.datasets.hashing import canonical_json
from magistrate.metrics.aggregate import aggregate
from magistrate_contracts import (
    CaseResult,
    Executed,
    ExecutionMode,
    InfraError,
    MetricDefinition,
    RunArtifact,
    SuiteConfig,
    Totals,
)

if TYPE_CHECKING:
    from magistrate.runner.execute import PairResult

__all__ = ["build_artifact", "case_result", "config_data", "config_hash"]


def config_data(config: SuiteConfig) -> dict[str, Any]:
    """The validated config before interpolation, as the JSON that is hashed.

    `target.modes` is a set: sorted, and left out when empty, so that a config written before
    contracts 0.6.0 keeps its hash. `trace_resolvers` is left out when empty for the same reason
    (contracts 0.10.0).
    """
    data = config.model_dump(mode="json")
    modes = data["target"].pop("modes", [])
    if modes:
        data["target"]["modes"] = sorted(modes)
    if not data.get("trace_resolvers"):
        data.pop("trace_resolvers", None)
    return data


def config_hash(config: SuiteConfig) -> str:
    """SHA-256 of the validated config before interpolation: no secret ever enters it."""
    digest = hashlib.sha256(canonical_json(config_data(config))).hexdigest()
    return f"sha256:{digest}"


def case_result(pair: "PairResult") -> CaseResult:
    """The unscored `CaseResult` of a pair: the outcome, or the infrastructure error."""
    latency_ms = pair.latency_s * 1000
    if isinstance(pair.result, Executed):
        return CaseResult(
            case_id=pair.case_id,
            repetition=pair.repetition,
            outcome=pair.result.outcome,
            latency_ms=latency_ms,
            baseline_trace_ref=pair.baseline_trace_ref,
            cached=pair.cached,
        )
    return CaseResult(
        case_id=pair.case_id,
        repetition=pair.repetition,
        outcome=None,
        latency_ms=latency_ms,
        infra_error=InfraError(detail=pair.result.detail, attempts=pair.attempts, kind=pair.kind),
        baseline_trace_ref=pair.baseline_trace_ref,
    )


def _totals(cases: list[CaseResult], duration_s: float) -> Totals:
    cost = sum(
        result.outcome.usage.cost_usd
        for result in cases
        if result.outcome is not None and result.outcome.usage.cost_usd is not None
    )
    # Only infrastructure errors: an agent error is a result, scored by the metrics (ADR-0004).
    errors = sum(1 for result in cases if result.infra_error is not None)
    return Totals(
        cost_usd=float(cost),
        duration_s=duration_s,
        error_rate=errors / len(cases) if cases else 0.0,
    )


def build_artifact(
    *,
    run_id: str,
    created_at: datetime,
    config: SuiteConfig,
    mode: ExecutionMode | None = None,
    dataset_hash: str,
    results: Iterable[CaseResult],
    metrics: Mapping[str, MetricDefinition],
    duration_s: float,
    baseline_run_id: str | None = None,
    target_version: str | None = None,
    derived_from: str | None = None,
    totals: Totals | None = None,
) -> RunArtifact:
    """Cases sorted by (`case_id`, `repetition`), whatever the completion order.

    `results` are already scored; `aggregates` has one entry per metric of `metrics`. `mode` is
    the effective mode of the run (RUN-06); `target.mode` when omitted. `baseline_run_id` is the
    run a `hybrid` run reused (RUN-11). `target_version` is recorded as given and is never part
    of the `config_hash`. `derived_from` is the run a rescore comes from (RSC-02); `totals`
    replaces the ones computed from the cases (a rescore keeps the totals of the target run).
    """
    cases = sorted(results, key=lambda result: (result.case_id, result.repetition))
    return RunArtifact(
        run_id=run_id,
        created_at=created_at,
        suite=config.suite,
        baseline_run_id=baseline_run_id,
        derived_from=derived_from,
        target_version=target_version,
        mode=config.target.mode if mode is None else mode,
        config_hash=config_hash(config),
        dataset_hash=dataset_hash,
        metrics=dict(metrics),
        cases=cases,
        aggregates=aggregate(
            cases,
            metrics,
            stats=config.stats,
            types={name: definition.type for name, definition in metrics.items()},
        ),
        totals=totals if totals is not None else _totals(cases, max(0.0, duration_s)),
    )
