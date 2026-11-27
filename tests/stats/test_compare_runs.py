"""Comparing two `RunArtifact`s (spec stats, "Comparação pareada por caso"; spec cli)."""

import pytest

from magistrate.compare import RunMismatchError, compare_runs
from magistrate_contracts import JudgeDefinition, StatsConfig
from tests.stats.runs import OTHER_HASH, definition, make_run

BASE_ID = "01M8EM30PKJ6Q6ADRG6YM7K93F"
HEAD_ID = "01M8EM31Q91XSQ9NGZPGQ48JPX"


def test_cases_are_paired_by_id_and_unpaired_ones_counted() -> None:
    base = make_run(BASE_ID, {c: {"m": [0.5]} for c in "ABC"})
    head = make_run(HEAD_ID, {c: {"m": [0.7]} for c in "BCD"})

    [result] = compare_runs(base, head, StatsConfig()).metrics

    assert result.comparison is not None
    assert result.comparison.n == 2
    assert result.comparison.delta == pytest.approx(0.2)
    assert (result.base_only, result.head_only) == (1, 1)


def test_repetitions_are_averaged_and_do_not_multiply_n() -> None:
    base = make_run(BASE_ID, {f"c{i}": {"m": [0.1 * i, 0.1 * i, 0.2]} for i in range(20)})
    head = make_run(HEAD_ID, {f"c{i}": {"m": [0.1 * i, 0.3, None]} for i in range(20)})

    [result] = compare_runs(base, head, StatsConfig()).metrics

    assert result.comparison is not None
    assert result.comparison.n == 20


def test_metric_only_in_one_run() -> None:
    base = make_run(BASE_ID, {"A": {"m": [1.0]}, "B": {"m": [0.0]}})
    head = make_run(HEAD_ID, {"A": {"m": [1.0], "new": [1.0]}, "B": {"m": [0.0], "new": [0.0]}})

    results = {r.name: r for r in compare_runs(base, head, StatsConfig()).metrics}

    assert results["new"].comparison is None
    assert results["new"].problem == "not in the base run"
    assert results["m"].comparison is not None


def test_metric_dropped_in_head_is_listed_after_head_metrics() -> None:
    base = make_run(BASE_ID, {"A": {"old": [1.0], "m": [1.0]}})
    head = make_run(HEAD_ID, {"A": {"m": [1.0]}})

    results = compare_runs(base, head, StatsConfig()).metrics

    assert [r.name for r in results] == ["m", "old"]
    assert results[1].problem == "not in the head run"


def test_changed_type_or_direction_is_not_comparable() -> None:
    base = make_run(BASE_ID, {"A": {"m": [1.0]}}, metrics={"m": definition("binary")})
    head = make_run(
        HEAD_ID, {"A": {"m": [1.0]}}, metrics={"m": definition("ordinal", "lower_is_better")}
    )

    [result] = compare_runs(base, head, StatsConfig()).metrics

    assert result.comparison is None
    assert result.problem == (
        "not comparable: type binary -> ordinal, direction higher_is_better -> lower_is_better"
    )


def test_run_without_definitions() -> None:
    base = make_run(BASE_ID, {"A": {"m": [1.0]}}, metrics={})
    head = make_run(HEAD_ID, {"A": {"m": [1.0]}})

    [result] = compare_runs(base, head, StatsConfig()).metrics

    assert result.problem is not None
    assert "base run has no metric definitions" in result.problem


def test_changed_judge_and_kind_are_noted_but_compared() -> None:
    judge = JudgeDefinition(
        provider="anthropic",
        model="claude-sonnet-5-5",
        temperature=0,
        max_tokens=512,
        mode="replay",
        rubric_hash=OTHER_HASH,
        prompt_version=1,
    )
    base = make_run(BASE_ID, {"A": {"m": [1.0]}, "B": {"m": [2.0]}})
    head_definition = definition(kind="builtin.judge").model_copy(update={"judge": judge})
    head = make_run(HEAD_ID, {"A": {"m": [1.0]}, "B": {"m": [2.0]}}, metrics={"m": head_definition})

    [result] = compare_runs(base, head, StatsConfig()).metrics

    assert result.comparison is not None
    assert result.notes == (
        "judge definition changed between the runs",
        "kind changed: builtin.field -> builtin.judge",
    )


def test_forced_mcnemar_on_proportions_is_a_problem_not_a_crash() -> None:
    metrics = {"m": definition("binary")}
    base = make_run(BASE_ID, {"A": {"m": [1.0, 0.0]}, "B": {"m": [1.0, 1.0]}}, metrics=metrics)
    head = make_run(HEAD_ID, {"A": {"m": [1.0, 1.0]}, "B": {"m": [0.0, 1.0]}}, metrics=metrics)

    [result] = compare_runs(base, head, StatsConfig(method="mcnemar")).metrics

    assert result.comparison is None
    assert result.problem is not None
    assert "0/1" in result.problem


def test_different_suites_are_refused() -> None:
    base = make_run(BASE_ID, {"A": {"m": [1.0]}}, suite="one")
    head = make_run(HEAD_ID, {"A": {"m": [1.0]}}, suite="two")

    with pytest.raises(RunMismatchError, match="'one' and 'two'"):
        compare_runs(base, head, StatsConfig())


def test_dataset_change_is_flagged() -> None:
    base = make_run(BASE_ID, {"A": {"m": [1.0]}})
    head = make_run(HEAD_ID, {"A": {"m": [1.0]}}, dataset_hash=OTHER_HASH)

    assert compare_runs(base, head, StatsConfig()).dataset_changed
    assert not compare_runs(base, base, StatsConfig()).dataset_changed


def test_critical_flag_comes_from_the_definition() -> None:
    metrics = {"m": definition("binary", critical=True)}
    base = make_run(BASE_ID, {"A": {"m": [1.0]}}, metrics=metrics)
    head = make_run(HEAD_ID, {"A": {"m": [0.0]}}, metrics=metrics)

    [result] = compare_runs(base, head, StatsConfig()).metrics

    assert result.critical


def test_forced_mcnemar_on_a_continuous_metric_is_noted() -> None:
    base = make_run(BASE_ID, {"A": {"m": [1.0]}, "B": {"m": [2.0]}})
    head = make_run(HEAD_ID, {"A": {"m": [1.5]}, "B": {"m": [2.5]}})

    [result] = compare_runs(base, head, StatsConfig(method="mcnemar")).metrics

    assert result.comparison is not None
    assert result.comparison.method == "paired_bootstrap"
    assert result.notes == (
        "method mcnemar applies to binary metrics; continuous uses paired_bootstrap",
    )
