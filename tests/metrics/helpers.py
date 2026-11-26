"""Helpers for the metric tests."""

import asyncio
import atexit
import shutil
import tempfile
from importlib.metadata import EntryPoint, distributions
from pathlib import Path
from typing import Any
from uuid import uuid4

from pydantic import JsonValue

from magistrate.metrics.base import Sample
from magistrate.metrics.registry import ENTRY_POINT_GROUP, MetricRegistry
from magistrate.metrics.resolve import ResolvedMetric, resolve_metrics
from magistrate.metrics.scoring import score_result
from magistrate.metrics.values import check
from magistrate_contracts import Case, CaseOutcome, CaseResult, SuiteConfig

CONFIG_PATH = Path("magistrate.yaml")


_SITES = Path(tempfile.mkdtemp(prefix="magistrate-entry-points-"))
atexit.register(shutil.rmtree, _SITES, ignore_errors=True)


def entry_point(name: str, value: str, dist: str | None = None) -> EntryPoint:
    """An entry point of the `magistrate.metrics` group.

    With `dist`, it comes from a real (minimal) distribution written to disk and read back with
    `importlib.metadata`, so `ep.dist.name` is set the way an installed package sets it.
    Without it, the entry point has no distribution, as when built by hand.
    """
    if dist is None:
        return EntryPoint(name=name, value=value, group=ENTRY_POINT_GROUP)
    site = _SITES / uuid4().hex
    info = site / f"{dist.replace('-', '_')}-0.0.0.dist-info"
    info.mkdir(parents=True)
    metadata = f"Metadata-Version: 2.1\nName: {dist}\nVersion: 0.0.0\n"
    (info / "METADATA").write_text(metadata, encoding="utf-8")
    entry_points = f"[{ENTRY_POINT_GROUP}]\n{name} = {value}\n"
    (info / "entry_points.txt").write_text(entry_points, encoding="utf-8")
    [found] = [
        ep
        for distribution in distributions(path=[str(site)])
        for ep in distribution.entry_points
        if ep.group == ENTRY_POINT_GROUP
    ]
    return found


def suite_config(*metrics: dict[str, Any]) -> SuiteConfig:
    return SuiteConfig.model_validate(
        {
            "suite": "demo",
            "target": {"kind": "shell", "command": ["agent"]},
            "dataset": {"path": "cases.jsonl"},
            "metrics": list(metrics),
        }
    )


def resolve(
    *metrics: dict[str, Any], registry: MetricRegistry | None = None, root: Path = Path()
) -> tuple[ResolvedMetric, ...]:
    return resolve_metrics(
        suite_config(*metrics),
        config_path=CONFIG_PATH,
        root=root.resolve(),
        registry=registry or MetricRegistry([]),
    )


def one(
    metric: dict[str, Any], *, registry: MetricRegistry | None = None, root: Path = Path()
) -> ResolvedMetric:
    [resolved] = resolve({"name": "m"} | metric, registry=registry, root=root)
    return resolved


def sample(
    output: JsonValue = None,
    *,
    expected: JsonValue = None,
    latency_ms: float = 10.0,
    **outcome: Any,  # noqa: ANN401 - CaseOutcome fields
) -> Sample:
    return Sample(
        case=Case(id="c1", input={}, expected=expected),
        outcome=CaseOutcome(output=output, **outcome),
        latency_ms=latency_ms,
        repetition=0,
    )


def score(metric: ResolvedMetric, smp: Sample) -> float | None:
    """The checked score, as the run stores it; exceptions propagate."""
    value = metric.scorer.score(smp)
    assert not asyncio.iscoroutine(value)
    return check(value, metric.definition.type)


def scored(metric: ResolvedMetric, smp: Sample) -> CaseResult:
    """The pair result as the run stores it, scoring errors included."""
    result = CaseResult(
        case_id=smp.case.id, repetition=0, outcome=smp.outcome, latency_ms=smp.latency_ms
    )
    return asyncio.run(score_result(result, smp.case, [metric]))
