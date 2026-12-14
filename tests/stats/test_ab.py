"""A/B of N variants with Holm (spec ab-testing)."""

import math

import numpy as np
import pytest

from magistrate.ab import Variant, VariantError, compare_variants
from magistrate.compare import compare_runs
from magistrate_contracts import RunArtifact, StatsConfig
from tests.stats.runs import OTHER_HASH, definition, make_run
from tests.stats.simulation import simulate_family

STATS = StatsConfig(resamples=500, seed=1)


def run_id(index: int) -> str:
    return f"01M8EM30PKJ6Q6ADRG6YM7K9{index:02d}"


def run_of(index: int, values: list[float], metric: str = "m", **kwargs: object) -> RunArtifact:
    return make_run(
        run_id(index),
        {f"c{i}": {metric: [v]} for i, v in enumerate(values)},
        **kwargs,  # type: ignore[arg-type]
    )


def noise(seed: int, n: int = 30) -> np.ndarray:
    return np.random.default_rng(seed).normal(0.5, 0.05, n)


def variants(*runs: RunArtifact, labels: str = "abcdef") -> list[Variant]:
    return [Variant(labels[i], run) for i, run in enumerate(runs)]


def test_pairs_follow_the_given_order() -> None:
    base = noise(1)
    result = compare_variants(
        variants(run_of(1, list(base)), run_of(2, list(base + 0.1)), run_of(3, list(base + 0.2))),
        STATS,
    )

    [metric] = result.metrics
    assert [(p.head, p.base) for p in metric.pairs] == [("b", "a"), ("c", "a"), ("c", "b")]
    assert metric.family_size == 3


def test_two_variants_equal_compare_runs() -> None:
    base = noise(1)
    head = base + noise(2) - 0.5 + 0.03
    a, b = run_of(1, list(base)), run_of(2, list(head))

    [metric] = compare_variants(variants(a, b), STATS).metrics
    [pair] = metric.pairs
    [expected] = compare_runs(a, b, STATS).metrics

    assert expected.comparison is not None
    c = expected.comparison
    assert pair.comparison == c
    # The bootstrap has no p-value in `compare`; the A/B adds a randomization test, so its
    # verdict is `compare`'s or, when that test does not reject, `inconclusive`.
    assert pair.verdict in (c.verdict, "inconclusive")
    assert pair.p_holm == pair.p_value


def test_holm_step_levels_and_adjusted_p_values() -> None:
    base = noise(1)
    result = compare_variants(
        variants(run_of(1, list(base)), run_of(2, list(base + 0.2)), run_of(3, list(base + 0.2))),
        STATS,
    )

    [metric] = result.metrics
    levels = sorted(p.level for p in metric.pairs if p.level is not None)
    assert levels[0] == pytest.approx(0.95)
    assert levels[-1] == pytest.approx(1 - 0.05 / 3)
    for pair in metric.pairs:
        assert pair.p_value is not None
        assert pair.p_holm is not None
        assert pair.p_holm >= pair.p_value


def test_a_pair_after_the_stopping_step_is_inconclusive_with_a_large_adjusted_p() -> None:
    base = noise(1)
    result = compare_variants(
        variants(run_of(1, list(base)), run_of(2, list(base + 0.2)), run_of(3, list(base + 0.2))),
        STATS,
    )

    [metric] = result.metrics
    by_head = {(p.head, p.base): p for p in metric.pairs}
    assert by_head[("b", "a")].verdict == "improved"
    assert by_head[("c", "a")].verdict == "improved"
    assert by_head[("c", "b")].verdict == "inconclusive"


def test_metric_in_only_some_variants_leaves_the_family() -> None:
    base = noise(1)
    a = run_of(1, list(base), "tone")
    b = run_of(2, list(base + 0.1), "tone")
    c = run_of(3, list(base), "other")

    result = compare_variants(variants(a, b, c), STATS)

    tone = next(m for m in result.metrics if m.name == "tone")
    assert tone.family_size == 1
    by_head = {(p.head, p.base): p for p in tone.pairs}
    assert by_head[("b", "a")].verdict == "improved"
    assert by_head[("c", "a")].verdict is None
    assert by_head[("c", "a")].problem == "not in the head run"
    assert tone.means["c"] is None


def test_pair_with_a_single_case_is_left_out_of_the_family() -> None:
    a = run_of(1, [0.5, 0.6, 0.7])
    b = make_run(run_id(2), {"c0": {"m": [0.5]}, "z": {"m": [0.1]}})

    [metric] = compare_variants(variants(a, b), STATS).metrics

    assert metric.family_size == 0
    [pair] = metric.pairs
    assert pair.verdict == "inconclusive"
    assert pair.p_holm is None


def test_the_variant_better_than_all_wins() -> None:
    base = noise(1)
    result = compare_variants(
        variants(run_of(1, list(base)), run_of(2, list(base + 0.1)), run_of(3, list(base + 0.25))),
        STATS,
    )

    assert result.decision_metric == "m"
    assert result.winner == "c"
    assert result.best == "c"
    assert result.not_behind == ("c",)


def test_lower_is_better_flips_the_winner() -> None:
    base = noise(1)
    metrics = {"m": definition("continuous", "lower_is_better")}
    result = compare_variants(
        variants(
            run_of(1, list(base), metrics=metrics),
            run_of(2, list(base - 0.2), metrics=metrics),
        ),
        STATS,
    )

    assert result.winner == "b"


def test_technical_tie_has_no_winner() -> None:
    base = noise(1)
    nudge = noise(5) - 0.5
    result = compare_variants(
        variants(
            run_of(1, list(base)),
            run_of(2, list(base + 0.2)),
            run_of(3, list(base + 0.2 + nudge * 0.01)),
        ),
        STATS,
    )

    assert result.winner is None
    assert result.best in ("b", "c")
    assert set(result.not_behind) == {"b", "c"}


def test_decision_metric_defaults_to_the_first_critical_one() -> None:
    values = {f"c{i}": {"x": [0.5], "y": [0.5]} for i in range(5)}
    metrics = {"x": definition(), "y": definition(critical=True)}
    a = make_run(run_id(1), values, metrics=metrics)
    b = make_run(run_id(2), values, metrics=metrics)

    assert compare_variants(variants(a, b), STATS).decision_metric == "y"
    assert compare_variants(variants(a, b), STATS, "x").decision_metric == "x"


def test_unknown_decision_metric_is_an_error() -> None:
    a, b = run_of(1, [0.1, 0.2, 0.3]), run_of(2, [0.1, 0.2, 0.3])

    with pytest.raises(VariantError, match="'nope'"):
        compare_variants(variants(a, b), STATS, "nope")


def test_variants_must_be_valid() -> None:
    a, b = run_of(1, [0.1, 0.2, 0.3]), run_of(2, [0.1, 0.2, 0.3])
    other_suite = run_of(3, [0.1, 0.2, 0.3], suite="other")

    with pytest.raises(VariantError, match="at least two"):
        compare_variants(variants(a), STATS)
    with pytest.raises(VariantError, match=r"'demo'.*'other'"):
        compare_variants(variants(a, other_suite), STATS)
    with pytest.raises(VariantError, match="more than once"):
        compare_variants([Variant("a", a), Variant("b", a)], STATS)
    with pytest.raises(VariantError, match="'v2'"):
        compare_variants([Variant("v2", a), Variant("v2", b)], STATS)


def test_different_datasets_are_flagged() -> None:
    a = run_of(1, [0.1, 0.2, 0.3])
    b = run_of(2, [0.1, 0.2, 0.3], dataset_hash=OTHER_HASH)

    assert compare_variants(variants(a, b), STATS).dataset_changed is True


def test_holm_keeps_the_family_wise_error_in_a_a_a() -> None:
    """Observed in ADR-0017: with Holm over the randomization p-values the error stays at 5%."""
    corrected, uncorrected = simulate_family(simulations=1000, n=30, seed=7)

    assert corrected <= 0.05 + 2 * math.sqrt(0.05 * 0.95 / 1000)
    assert corrected < uncorrected / 2


def test_a_variant_without_the_decision_metric_is_not_a_technical_tie() -> None:
    # Regression: `c` lacks the metric, so its pair with the best has no comparison.
    base = noise(1)
    result = compare_variants(
        variants(
            run_of(1, list(base)),
            run_of(2, list(base + 0.2)),
            run_of(3, list(base), metric="other"),
        ),
        STATS,
        decision_metric="m",
    )

    assert result.winner is None
    assert result.best == "b"
    assert result.not_behind == ("b",)
