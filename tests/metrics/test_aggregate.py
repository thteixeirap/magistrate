"""Per-metric aggregates (design D9, spec "Agregados por métrica")."""

from hypothesis import given
from hypothesis import strategies as st

from magistrate.metrics.aggregate import aggregate
from magistrate_contracts import Aggregate, CaseResult, StatsConfig


def result(case_id: str, repetition: int, **scores: float | None) -> CaseResult:
    return CaseResult(
        case_id=case_id, repetition=repetition, outcome=None, scores=scores, latency_ms=0
    )


def test_repetitions_are_averaged_per_case() -> None:
    results = [
        result("A", 0, m=1),
        result("A", 1, m=0),
        result("B", 0, m=1),
        result("B", 1, m=1),
        result("C", 0, m=None),
        result("C", 1, m=None),
    ]

    assert aggregate(results, ["m"]) == {"m": Aggregate(n=2, mean=0.75)}


def test_partial_nulls_in_repetitions() -> None:
    results = [result("A", 0, m=1), result("A", 1, m=None), result("B", 0, m=0)]

    assert aggregate(results, ["m"]) == {"m": Aggregate(n=2, mean=0.5)}


def test_no_score() -> None:
    results = [result("A", 0, m=None), result("B", 0)]

    assert aggregate(results, ["m", "other"]) == {
        "m": Aggregate(n=0, mean=None),
        "other": Aggregate(n=0, mean=None),
    }


def test_order_of_names_is_kept() -> None:
    assert list(aggregate([], ["b", "a"])) == ["b", "a"]


scores = st.floats(min_value=-1e6, max_value=1e6, allow_nan=False)


@given(st.lists(st.lists(scores, min_size=1, max_size=3), min_size=1, max_size=20))
def test_mean_is_between_the_smallest_and_largest_score(per_case: list[list[float]]) -> None:
    results = [
        result(f"c{i}", repetition, m=score)
        for i, case_scores in enumerate(per_case)
        for repetition, score in enumerate(case_scores)
    ]
    flat = [score for case_scores in per_case for score in case_scores]

    [summary] = aggregate(results, ["m"]).values()

    assert summary.n == len(per_case)
    assert summary.mean is not None
    assert min(flat) <= summary.mean <= max(flat)


def test_interval_needs_the_stats_config() -> None:
    results = [result("A", 0, m=1), result("B", 0, m=0)]

    assert aggregate(results, ["m"])["m"].ci is None


def test_binary_interval_is_wilson() -> None:
    results = [result(f"c{i}", 0, m=1 if i < 8 else 0) for i in range(10)]

    ci = aggregate(results, ["m"], stats=StatsConfig(), types={"m": "binary"})["m"].ci

    assert ci is not None
    assert (round(ci.low, 4), round(ci.high, 4), ci.level) == (0.4902, 0.9433, 0.95)


def test_interval_of_a_single_continuous_case_is_none() -> None:
    [summary] = aggregate([result("A", 0, m=0.4)], ["m"], stats=StatsConfig()).values()

    assert summary.ci is None
    assert summary.mean == 0.4


def test_no_score_has_no_interval() -> None:
    [summary] = aggregate([result("A", 0, m=None)], ["m"], stats=StatsConfig()).values()

    assert summary == Aggregate(n=0, mean=None, ci=None)


@given(st.lists(scores, min_size=2, max_size=20))
def test_interval_contains_the_mean(values: list[float]) -> None:
    results = [result(f"c{i}", 0, m=value) for i, value in enumerate(values)]

    [summary] = aggregate(results, ["m"], stats=StatsConfig(resamples=200, confidence=0.9)).values()

    assert summary.ci is not None
    assert summary.mean is not None
    assert summary.ci.low <= summary.mean <= summary.ci.high
    assert summary.ci.level == 0.9
