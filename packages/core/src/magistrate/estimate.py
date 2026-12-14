"""Sizing a dataset before running it: cases, power, MDE and cost (STA-08, UC-4).

Reads recorded runs of one suite for the noise each metric will show, and answers, for an
effect `d`: how many cases detect it with the wanted power, how much power the reference runs
had, how large an effect they could catch, and what a run of that size costs and takes.
The power models are those of the MDE of `compare` (`magistrate.stats.power`), so the plan and
the verdict agree (ADR-0017).
"""

import math
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal

import numpy as np

from magistrate.metrics.aggregate import case_means
from magistrate.stats.power import (
    POWER,
    binary_mde,
    binary_power,
    binary_required_n,
    continuous_mde,
    continuous_power,
    continuous_required_n,
)
from magistrate_contracts import Direction, MetricType, RunArtifact, StatsConfig

__all__ = [
    "CURVE_SIZES",
    "MetricPlan",
    "Plan",
    "PlanError",
    "PlanUsageError",
    "PowerPoint",
    "Projection",
    "VarianceSource",
    "plan",
]

VarianceSource = Literal["paired", "repetitions", "unpaired_bound"]
CURVE_SIZES = (10, 20, 30, 50, 100, 200, 500)


class PlanError(ValueError):
    """The runs cannot be used to plan (different suites, no runs, unknown metric)."""


class PlanUsageError(ValueError):
    """An argument of the plan is out of range (effect, power, variants)."""


@dataclass(frozen=True, slots=True)
class PowerPoint:
    n: int
    power: float


@dataclass(frozen=True, slots=True)
class Projection:
    """Cost and duration of one run of `n` cases, and of the `runs` runs of the A/B."""

    n: int
    runs: int
    cost_usd: float
    duration_s: float
    total_cost_usd: float
    total_duration_s: float


@dataclass(frozen=True, slots=True)
class MetricPlan:
    name: str
    type: MetricType | None
    direction: Direction | None
    source: VarianceSource | None = None
    problem: str | None = None
    """Why the metric has no plan."""
    binary: bool = False
    """The 0/1 model (McNemar) was used; otherwise the paired t approximation."""
    noise: float | None = None
    """Binary model: fraction of pairs that flip at random."""
    sd: float | None = None
    """Continuous model: spread of the case differences."""
    reference_n: int | None = None
    power_at_reference: float | None = None
    mde: float | None = None
    required_n: int | None = None
    undetectable: str | None = None
    curve: tuple[PowerPoint, ...] = ()
    projection: Projection | None = None
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Plan:
    suite: str
    effect: float
    power: float
    variants: int
    confidence: float
    """The effective level: `1 - alpha / m` with `m = K(K-1)/2` comparisons."""
    runs: list[str]
    metrics: list[MetricPlan] = field(default_factory=list)
    assumption: str = (
        "the projection assumes the same repetitions and concurrency as the reference runs"
    )


@dataclass(frozen=True, slots=True)
class _Noise:
    source: VarianceSource
    binary: bool
    reference_n: int
    noise: float | None = None
    sd: float | None = None
    warnings: tuple[str, ...] = ()


def _zero_one(values: np.ndarray) -> bool:
    return bool(np.all((values == 0) | (values == 1)))


def _paired_noise(
    name: str, runs: Sequence[RunArtifact], metric_type: MetricType | None
) -> _Noise | str:
    first = case_means(runs[0].cases, name)
    pairs: list[tuple[np.ndarray, np.ndarray]] = []
    for run in runs[1:]:
        other = case_means(run.cases, name)
        shared = sorted(first.keys() & other.keys())
        if len(shared) >= 2:
            pairs.append(
                (
                    np.array([first[c] for c in shared]),
                    np.array([other[c] for c in shared]),
                )
            )
    if not pairs:
        return "fewer than 2 paired cases between the runs"
    binary = metric_type == "binary" and all(_zero_one(b) and _zero_one(h) for b, h in pairs)
    total = sum(b.size for b, _ in pairs)
    reference = round(total / len(pairs))
    if binary:
        flips = sum(
            2
            * min(
                int(np.count_nonzero((b == 1) & (h == 0))),
                int(np.count_nonzero((b == 0) & (h == 1))),
            )
            for b, h in pairs
        )
        return _Noise("paired", True, reference, noise=min(1.0, flips / total))
    degrees = sum(b.size - 1 for b, _ in pairs)
    pooled = sum(float(np.var(h - b, ddof=1)) * (b.size - 1) for b, h in pairs) / degrees
    return _Noise("paired", False, reference, sd=math.sqrt(pooled))


def _repetition_noise(name: str, run: RunArtifact) -> _Noise | None:
    by_case: dict[str, list[float]] = {}
    for result in run.cases:
        score = result.scores.get(name)
        if score is not None:
            by_case.setdefault(result.case_id, []).append(score)
    repeated = [values for values in by_case.values() if len(values) >= 2]
    if not repeated:
        return None
    degrees = sum(len(values) - 1 for values in repeated)
    within = sum(float(np.var(values, ddof=1)) * (len(values) - 1) for values in repeated)
    within /= degrees
    r = Counter(len(values) for values in by_case.values()).most_common(1)[0][0]
    sd = math.sqrt(2 * within / max(r, 1))
    warning = (
        "variance from the repetitions of one run (the noise of rerunning without a change): "
        "optimistic when the effect varies across cases; two runs give the paired estimate"
    )
    return _Noise("repetitions", False, len(by_case), sd=sd, warnings=(warning,))


def _unpaired_noise(name: str, run: RunArtifact, metric_type: MetricType | None) -> _Noise | str:
    values = np.array(list(case_means(run.cases, name).values()))
    if values.size < 2:
        return "fewer than 2 cases"
    warning = (
        "upper bound: assumes no correlation between the runs and ignores the gain of the "
        "pairing; two runs of the suite give a tighter plan"
    )
    if metric_type == "binary" and _zero_one(values):
        p = float(values.mean())
        return _Noise(
            "unpaired_bound", True, int(values.size), noise=2 * p * (1 - p), warnings=(warning,)
        )
    return _Noise(
        "unpaired_bound",
        False,
        int(values.size),
        sd=math.sqrt(2) * float(values.std(ddof=1)),
        warnings=(warning,),
    )


def _estimate_noise(
    name: str, runs: Sequence[RunArtifact], metric_type: MetricType | None
) -> _Noise | str:
    with_metric = [run for run in runs if case_means(run.cases, name)]
    if not with_metric:
        return "no scored cases in the runs"
    if len(with_metric) >= 2:
        return _paired_noise(name, with_metric, metric_type)
    repetitions = _repetition_noise(name, with_metric[0])
    if repetitions is not None:
        return repetitions
    return _unpaired_noise(name, with_metric[0], metric_type)


def _projection(
    runs: Sequence[RunArtifact], required_n: int | None, variants: int
) -> Projection | None:
    if required_n is None:
        return None
    per_case_cost = []
    per_case_time = []
    for run in runs:
        cases = len({result.case_id for result in run.cases})
        if cases:
            per_case_cost.append(run.totals.cost_usd / cases)
            per_case_time.append(run.totals.duration_s / cases)
    if not per_case_cost:
        return None
    cost = float(np.mean(per_case_cost)) * required_n
    duration = float(np.mean(per_case_time)) * required_n
    return Projection(
        n=required_n,
        runs=variants,
        cost_usd=cost,
        duration_s=duration,
        total_cost_usd=cost * variants,
        total_duration_s=duration * variants,
    )


def _plan_metric(
    name: str,
    runs: Sequence[RunArtifact],
    *,
    effect: float,
    power: float,
    level: float,
    variants: int,
) -> MetricPlan:
    definition = next((run.metrics[name] for run in runs if name in run.metrics), None)
    metric_type = definition.type if definition else None
    direction = definition.direction if definition else None
    noise = _estimate_noise(name, runs, metric_type)
    if isinstance(noise, str):
        return MetricPlan(name, metric_type, direction, problem=noise)
    undetectable = None
    mde: float | None
    if noise.binary:
        assert noise.noise is not None
        spread = noise.noise
        required = binary_required_n(effect, spread, level, power)
        if required is None:
            undetectable = (
                f"an effect of {effect:g} is larger than the {1 - spread:.4f} left once the "
                "random flips of the metric are counted: no number of cases detects it"
            )

        def power_at(n: int) -> float:
            return binary_power(n, effect, spread, level)

        mde = binary_mde(noise.reference_n, spread, level, power)
    else:
        assert noise.sd is not None
        sd = noise.sd
        required = continuous_required_n(effect, sd, level, power)

        def power_at(n: int) -> float:
            return continuous_power(n, effect, sd, level)

        mde = (
            continuous_mde(noise.reference_n, sd, level, power) if noise.reference_n >= 2 else None
        )
    sizes = sorted({*CURVE_SIZES, noise.reference_n, *([required] if required else [])})
    return MetricPlan(
        name=name,
        type=metric_type,
        direction=direction,
        source=noise.source,
        binary=noise.binary,
        noise=noise.noise,
        sd=noise.sd,
        reference_n=noise.reference_n,
        power_at_reference=power_at(noise.reference_n),
        mde=mde,
        required_n=required,
        undetectable=undetectable,
        curve=tuple(PowerPoint(n, power_at(n)) for n in sizes),
        projection=_projection(runs, required, variants),
        warnings=noise.warnings,
    )


def plan(
    runs: Sequence[RunArtifact],
    *,
    effect: float,
    power: float = POWER,
    variants: int = 2,
    stats: StatsConfig | None = None,
    metrics: Sequence[str] | None = None,
) -> Plan:
    """Plan the number of cases for an effect `effect` from the noise of recorded `runs`."""
    stats = stats or StatsConfig()
    if effect <= 0:
        msg = "the effect must be positive"
        raise PlanUsageError(msg)
    if not 0 < power < 1:
        msg = "the power must be between 0 and 1"
        raise PlanUsageError(msg)
    if variants < 2:
        msg = "an A/B has at least 2 variants"
        raise PlanUsageError(msg)
    if not runs:
        msg = "at least one run is needed"
        raise PlanError(msg)
    suites = sorted({run.suite for run in runs})
    if len(suites) > 1:
        msg = "the runs belong to different suites: " + ", ".join(repr(s) for s in suites)
        raise PlanError(msg)
    available = list(runs[0].metrics) or list(runs[0].aggregates)
    names = list(available if metrics is None else metrics)
    unknown = [name for name in names if name not in available]
    if unknown:
        msg = f"metric not in the first run: {', '.join(repr(name) for name in unknown)}"
        raise PlanError(msg)
    comparisons = variants * (variants - 1) // 2
    level = stats.confidence if comparisons == 1 else 1 - (1 - stats.confidence) / comparisons
    return Plan(
        suite=runs[0].suite,
        effect=effect,
        power=power,
        variants=variants,
        confidence=level,
        runs=[run.run_id for run in runs],
        metrics=[
            _plan_metric(name, runs, effect=effect, power=power, level=level, variants=variants)
            for name in names
        ],
    )
