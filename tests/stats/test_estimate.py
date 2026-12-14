"""Sizing the dataset from recorded runs (spec power-planning)."""

import math
from collections.abc import Sequence

import numpy as np
import pytest

from magistrate.compare import compare_runs
from magistrate.estimate import CURVE_SIZES, PlanError, PlanUsageError, plan
from magistrate.stats.power import (
    binary_required_n,
    continuous_mde,
    continuous_power,
    continuous_required_n,
)
from magistrate_contracts import RunArtifact, StatsConfig, Totals
from tests.stats.runs import definition, make_run
from tests.stats.simulation import CONTINUOUS_NOISE, simulate


def run_id(index: int) -> str:
    return f"01M8EM30PKJ6Q6ADRG6YM7K9{index:02d}"


def run_of(index: int, values: Sequence[float], metric: str = "m", **kwargs: object) -> RunArtifact:
    return make_run(
        run_id(index),
        {f"c{i}": {metric: [float(v)]} for i, v in enumerate(values)},
        **kwargs,  # type: ignore[arg-type]
    )


def with_totals(run: RunArtifact, cost: float, duration: float) -> RunArtifact:
    return run.model_copy(
        update={"totals": Totals(cost_usd=cost, duration_s=duration, error_rate=0)}
    )


def test_two_runs_use_the_spread_of_the_paired_differences() -> None:
    rng = np.random.default_rng(1)
    base = rng.uniform(0.3, 0.9, 30)
    head = base + rng.normal(0, 0.1, 30)

    result = plan([run_of(1, list(base)), run_of(2, list(head))], effect=0.05)

    [metric] = result.metrics
    assert metric.source == "paired"
    assert metric.sd == pytest.approx(float(np.std(head - base, ddof=1)))
    assert metric.reference_n == 30
    assert not metric.warnings


def test_one_run_with_repetitions_uses_the_within_case_variance() -> None:
    scores = {
        f"c{i}": {"m": [0.5 + 0.01 * i - 0.1, 0.5 + 0.01 * i, 0.5 + 0.01 * i + 0.1]}
        for i in range(10)
    }

    [metric] = plan([make_run(run_id(1), scores)], effect=0.05).metrics

    assert metric.source == "repetitions"
    assert metric.sd == pytest.approx(math.sqrt(2 * 0.1**2 / 3))
    assert metric.reference_n == 10
    assert "optimistic" in metric.warnings[0]


def test_one_run_without_repetitions_is_an_upper_bound() -> None:
    values = [0.2, 0.4, 0.6, 0.8, 0.5]

    [metric] = plan([run_of(1, values)], effect=0.05).metrics

    assert metric.source == "unpaired_bound"
    assert metric.sd == pytest.approx(math.sqrt(2) * float(np.std(values, ddof=1)))
    assert "upper bound" in metric.warnings[0]


def test_binary_noise_is_the_symmetric_discordant_share() -> None:
    base = [1] * 10 + [0] * 10
    head = [1] * 8 + [0] * 2 + [1] * 3 + [0] * 7  # b = 2 lost, c = 3 gained
    metrics = {"m": definition("binary")}

    [metric] = plan(
        [run_of(1, base, metrics=metrics), run_of(2, head, metrics=metrics)], effect=0.1
    ).metrics

    assert metric.binary
    assert metric.noise == pytest.approx(2 * 2 / 20)
    assert metric.required_n == binary_required_n(0.1, 0.2, 0.95)


def test_binary_without_pairs_uses_the_bernoulli_bound() -> None:
    values = [1] * 15 + [0] * 5
    [metric] = plan([run_of(1, values, metrics={"m": definition("binary")})], effect=0.1).metrics

    assert metric.source == "unpaired_bound"
    assert metric.noise == pytest.approx(2 * 0.75 * 0.25)


def test_metric_without_enough_cases_has_no_plan() -> None:
    [metric] = plan([run_of(1, [0.5])], effect=0.05).metrics

    assert metric.problem == "fewer than 2 cases"
    assert metric.required_n is None
    paired = plan([run_of(1, [0.5]), run_of(2, [0.6])], effect=0.05).metrics[0]
    assert paired.problem == "fewer than 2 paired cases between the runs"


def test_continuous_plan_matches_the_power_functions() -> None:
    rng = np.random.default_rng(2)
    base = rng.uniform(0.3, 0.9, 40)
    head = base + rng.normal(0, 0.1, 40)

    [metric] = plan([run_of(1, list(base)), run_of(2, list(head))], effect=0.05).metrics

    assert metric.sd is not None
    assert metric.required_n == continuous_required_n(0.05, metric.sd, 0.95)
    assert metric.required_n is not None
    assert continuous_mde(metric.required_n, metric.sd, 0.95) <= 0.05
    assert continuous_power(metric.required_n, 0.05, metric.sd, 0.95) >= 0.8
    sizes = [point.n for point in metric.curve]
    assert sizes == sorted(set(sizes))
    assert {*CURVE_SIZES, 40, metric.required_n} == set(sizes)
    powers = [point.power for point in metric.curve]
    assert powers == sorted(powers)


def test_the_mde_of_the_plan_is_the_mde_of_compare() -> None:
    rng = np.random.default_rng(3)
    base = rng.uniform(0.3, 0.9, 30)
    head = base + rng.normal(0, 0.1, 30)
    a, b = run_of(1, list(base)), run_of(2, list(head))

    [metric] = plan([a, b], effect=0.05).metrics
    [compared] = compare_runs(a, b, StatsConfig()).metrics

    assert compared.comparison is not None
    assert metric.mde == pytest.approx(compared.comparison.mde)


def test_more_variants_ask_for_more_cases() -> None:
    rng = np.random.default_rng(4)
    base = rng.uniform(0.3, 0.9, 30)
    runs = [run_of(1, list(base)), run_of(2, list(base + rng.normal(0, 0.1, 30)))]

    two = plan(runs, effect=0.05, variants=2)
    four = plan(runs, effect=0.05, variants=4)

    assert two.confidence == 0.95
    assert four.confidence == pytest.approx(1 - 0.05 / 6)
    assert four.metrics[0].required_n > two.metrics[0].required_n  # type: ignore[operator]


def test_an_effect_beyond_the_noise_is_undetectable() -> None:
    base = [1] * 10 + [0] * 10
    head = [0] * 5 + [1] * 5 + [1] * 5 + [0] * 5
    metrics = {"m": definition("binary")}

    [metric] = plan(
        [run_of(1, base, metrics=metrics), run_of(2, head, metrics=metrics)], effect=0.95
    ).metrics

    assert metric.required_n is None
    assert metric.undetectable is not None
    assert metric.projection is None


def test_the_projection_scales_linearly_by_distinct_case() -> None:
    rng = np.random.default_rng(5)
    base = rng.uniform(0.3, 0.9, 20)
    head = base + rng.normal(0, 0.1, 20)
    a = with_totals(run_of(1, list(base)), 0.4, 60)
    b = with_totals(run_of(2, list(head)), 0.4, 60)

    [metric] = plan([a, b], effect=0.05, variants=3).metrics

    projection = metric.projection
    assert projection is not None
    n = metric.required_n
    assert n is not None
    assert projection.cost_usd == pytest.approx(0.02 * n)
    assert projection.duration_s == pytest.approx(3 * n)
    assert projection.total_cost_usd == pytest.approx(3 * 0.02 * n)
    assert projection.runs == 3


def test_selected_metrics_only() -> None:
    values = {f"c{i}": {"x": [0.1 * i], "y": [0.2]} for i in range(5)}
    run = make_run(run_id(1), values)

    assert sorted(m.name for m in plan([run], effect=0.1).metrics) == ["x", "y"]
    assert [m.name for m in plan([run], effect=0.1, metrics=["y"]).metrics] == ["y"]


def test_invalid_input() -> None:
    run = run_of(1, [0.1, 0.2, 0.3])

    with pytest.raises(PlanUsageError):
        plan([run], effect=0)
    with pytest.raises(PlanUsageError):
        plan([run], effect=0.1, power=1)
    with pytest.raises(PlanUsageError):
        plan([run], effect=0.1, variants=1)
    with pytest.raises(PlanError, match="at least one"):
        plan([], effect=0.1)
    with pytest.raises(PlanError, match="'nope'"):
        plan([run], effect=0.1, metrics=["nope"])
    with pytest.raises(PlanError, match="different suites"):
        plan([run, run_of(2, [0.1, 0.2, 0.3], suite="other")], effect=0.1)


def test_planned_power_is_confirmed_by_simulation() -> None:
    """Observed: see ADR-0017. The plan for d = 0.05 reaches the target power in simulation."""
    sd = math.sqrt(2) * CONTINUOUS_NOISE
    n = continuous_required_n(0.05, sd, 0.95)
    assert n is not None

    rates = simulate("continuous", n, 0.05, 400, seed=17)

    assert rates.regressed >= 0.70
    assert rates.improved == 0
