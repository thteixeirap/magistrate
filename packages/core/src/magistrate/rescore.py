"""Rescoring a stored run: new or changed scorers on recorded outputs (RSC-01, RSC-02).

No target is created or called: the outcomes come from the `run.json` and the cases from the
dataset (design D1 to D4 of the `rescoring` change).
"""

import random
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from typing import Any

from magistrate.datasets import Suite
from magistrate.metrics.registry import MetricRegistry
from magistrate.metrics.resolve import MetricConfigError, resolve_metrics
from magistrate.metrics.scoring import close_scorers, score_results
from magistrate.runner.artifact import build_artifact
from magistrate.runner.clock import Clock, SystemClock
from magistrate.runner.execute import with_judge_mode
from magistrate.runner.ulid import new_ulid
from magistrate.traces import build_trace_resolvers
from magistrate_contracts import CaseResult, JudgeMode, RunArtifact

__all__ = ["RescoreError", "RescoreResult", "rescore_run"]


class RescoreError(ValueError):
    """The run cannot be rescored with this suite or these metric names."""


@dataclass(frozen=True, slots=True)
class RescoreResult:
    """The derived run and the names of the metrics that were rescored."""

    artifact: RunArtifact
    rescored: tuple[str, ...]


def _check(source: RunArtifact, suite: Suite) -> None:
    if source.suite != suite.config.suite:
        msg = f"the run is of suite {source.suite!r}, the config is of suite {suite.config.suite!r}"
        raise RescoreError(msg)
    if source.dataset_hash != suite.dataset.hash:
        msg = (
            "the dataset changed since the run: "
            f"run {source.dataset_hash}, dataset {suite.dataset.hash}. "
            "If the run was made with --tag (or a different dataset.sample), "
            "rescore it with the same --tag and dataset.sample"
        )
        raise RescoreError(msg)
    known = {case.id for case in suite.dataset.cases}
    missing = sorted({case.case_id for case in source.cases} - known)
    if missing:
        msg = f"the run has cases that are not in the dataset: {', '.join(missing)}"
        raise RescoreError(msg)


def _merge(
    source: CaseResult, scored: CaseResult, order: list[str], rescored: Collection[str]
) -> CaseResult:
    scores: dict[str, float | None] = {}
    for name in order:
        scores[name] = scored.scores[name] if name in rescored else source.scores.get(name)
    keep: dict[str, Any] = {
        "scores": scores,
        "score_errors": {
            **{k: v for k, v in source.score_errors.items() if k not in rescored},
            **{k: v for k, v in scored.score_errors.items() if k in rescored},
        },
        "score_details": {
            **{k: v for k, v in source.score_details.items() if k not in rescored},
            **{k: v for k, v in scored.score_details.items() if k in rescored},
        },
    }
    return source.model_copy(update=keep)


async def rescore_run(
    source: RunArtifact,
    suite: Suite,
    *,
    metric_names: Collection[str] | None = None,
    judge_mode: JudgeMode | None = None,
    registry: MetricRegistry | None = None,
    environ: Mapping[str, str] | None = None,
    clock: Clock | None = None,
    rng: random.Random | None = None,
) -> RescoreResult:
    """Score the recorded outputs of `source` again with the metrics of `suite`.

    `metric_names` selects the metrics to rescore (all of the config when omitted); the other
    metrics of `source` are kept as they were. Raises `RescoreError` when the suite, the
    dataset or a name does not match, and `MetricConfigError` when a selected metric is invalid.
    """
    _check(source, suite)
    config = suite.config
    available = [metric.name for metric in config.metrics]
    selected = list(available) if metric_names is None else list(dict.fromkeys(metric_names))
    if not selected:
        msg = "no metric selected to rescore"
        raise RescoreError(msg)
    unknown = [name for name in selected if name not in available]
    if unknown:
        msg = f"unknown metric(s) {', '.join(unknown)}; the config has: {', '.join(available)}"
        raise RescoreError(msg)
    resolvers, resolver_issues = build_trace_resolvers(
        config,
        config_path=suite.config_path,
        root=suite.root,
        environ=dict(environ) if environ is not None else None,
    )
    try:
        resolved = resolve_metrics(
            with_judge_mode(config, judge_mode),
            config_path=suite.config_path,
            root=suite.root,
            registry=registry,
            environ=dict(environ) if environ is not None else None,
            only=set(selected),
            trace_resolvers=resolvers,
            extra_issues=resolver_issues,
        )
    except MetricConfigError as exc:
        await close_scorers(exc.built)
        if resolvers is not None:
            await resolvers.aclose()
        raise
    try:
        scored = await score_results(
            source.cases,
            {case.id: case for case in suite.dataset.cases},
            resolved,
            concurrency=config.run.concurrency,
        )
    finally:
        await close_scorers(resolved)
        if resolvers is not None:
            await resolvers.aclose()

    names = [metric.name for metric in resolved]
    definitions = dict(source.metrics)
    for metric in resolved:
        definitions[metric.name] = metric.definition
    by_key = {(case.case_id, case.repetition): case for case in source.cases}
    merged = [
        _merge(by_key[(result.case_id, result.repetition)], result, list(definitions), names)
        for result in scored
    ]
    now = (clock or SystemClock()).now_utc()
    artifact = build_artifact(
        run_id=new_ulid(now, rng or random.Random()),  # noqa: S311 - ULID randomness
        created_at=now,
        config=config,
        mode=source.mode,
        dataset_hash=source.dataset_hash,
        results=merged,
        metrics=definitions,
        duration_s=source.totals.duration_s,
        baseline_run_id=source.baseline_run_id,
        target_version=source.target_version,
        derived_from=source.run_id,
        totals=source.totals,
    ).model_copy(update={"git": source.git})
    return RescoreResult(artifact=artifact, rescored=tuple(names))
