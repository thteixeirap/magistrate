"""Building the `RunArtifact` from the pair results (design D10, ADR-0004)."""

import hashlib
from collections.abc import Iterable
from datetime import datetime
from typing import TYPE_CHECKING

from magistrate.datasets.hashing import canonical_json
from magistrate_contracts import (
    CaseResult,
    Executed,
    InfraError,
    RunArtifact,
    SuiteConfig,
    Totals,
)

if TYPE_CHECKING:
    from magistrate.runner.execute import PairResult

__all__ = ["build_artifact", "config_hash"]


def config_hash(config: SuiteConfig) -> str:
    """SHA-256 of the validated config before interpolation: no secret ever enters it."""
    digest = hashlib.sha256(canonical_json(config.model_dump(mode="json"))).hexdigest()
    return f"sha256:{digest}"


def _case_result(pair: "PairResult") -> CaseResult:
    latency_ms = pair.latency_s * 1000
    if isinstance(pair.result, Executed):
        return CaseResult(
            case_id=pair.case_id,
            repetition=pair.repetition,
            outcome=pair.result.outcome,
            latency_ms=latency_ms,
        )
    return CaseResult(
        case_id=pair.case_id,
        repetition=pair.repetition,
        outcome=None,
        latency_ms=latency_ms,
        infra_error=InfraError(detail=pair.result.detail, attempts=pair.attempts, kind=pair.kind),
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
    dataset_hash: str,
    results: Iterable["PairResult"],
    duration_s: float,
) -> RunArtifact:
    """Cases sorted by (`case_id`, `repetition`), whatever the completion order."""
    cases = sorted(
        (_case_result(pair) for pair in results),
        key=lambda result: (result.case_id, result.repetition),
    )
    return RunArtifact(
        run_id=run_id,
        created_at=created_at,
        suite=config.suite,
        mode=config.target.mode,
        config_hash=config_hash(config),
        dataset_hash=dataset_hash,
        cases=cases,
        totals=_totals(cases, max(0.0, duration_s)),
    )
