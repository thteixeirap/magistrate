"""`RunArtifact`s built from per-case scores, for the comparison tests."""

from collections.abc import Mapping, Sequence

from magistrate_contracts import CaseResult, MetricDefinition, RunArtifact, Totals

HASH = "sha256:" + "0" * 64
OTHER_HASH = "sha256:" + "1" * 64


def definition(
    metric_type: str = "continuous",
    direction: str = "higher_is_better",
    *,
    critical: bool = False,
    kind: str = "builtin.field",
) -> MetricDefinition:
    return MetricDefinition.model_validate(
        {"kind": kind, "type": metric_type, "direction": direction, "critical": critical}
    )


def make_run(
    run_id: str,
    scores: Mapping[str, Mapping[str, Sequence[float | None]]],
    *,
    metrics: Mapping[str, MetricDefinition] | None = None,
    suite: str = "demo",
    dataset_hash: str = HASH,
) -> RunArtifact:
    """`scores` maps case id to metric name to the score of each repetition."""
    cases = [
        CaseResult(
            case_id=case_id,
            repetition=repetition,
            outcome=None,
            scores={name: values[repetition] for name, values in by_metric.items()},
            latency_ms=0,
        )
        for case_id, by_metric in scores.items()
        for repetition in range(max(len(values) for values in by_metric.values()))
    ]
    names = {name for by_metric in scores.values() for name in by_metric}
    return RunArtifact(
        run_id=run_id,
        created_at="2026-11-27T00:00:00Z",  # type: ignore[arg-type]
        suite=suite,
        mode="live",  # type: ignore[arg-type]
        config_hash=HASH,
        dataset_hash=dataset_hash,
        metrics=dict(metrics) if metrics is not None else {name: definition() for name in names},
        cases=cases,
        totals=Totals(cost_usd=0, duration_s=0, error_rate=0),
    )
