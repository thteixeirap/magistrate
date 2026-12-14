"""Paired comparison and verdict (spec stats, "Comparação pareada por caso" and "Veredito")."""

import numpy as np
import pytest

from magistrate.stats.compare import (
    DEFAULT_SEED,
    MethodError,
    compare_paired,
    min_bootstrap_pairs,
    seed_of,
)
from magistrate.stats.mcnemar import PairedCounts, mcnemar_exact_p, newcombe_interval
from magistrate_contracts import StatsConfig


def table(both: int, base_only: int, head_only: int, neither: int) -> tuple[list[int], list[int]]:
    base = [1] * both + [1] * base_only + [0] * head_only + [0] * neither
    head = [1] * both + [0] * base_only + [1] * head_only + [0] * neither
    return base, head


def test_binary_uses_mcnemar_and_newcombe() -> None:
    base, head = table(36, 12, 2, 0)

    result = compare_paired(
        base, head, metric_type="binary", direction="higher_is_better", config=StatsConfig()
    )

    counts = PairedCounts(36, 12, 2, 0)
    assert result.method == "mcnemar"
    assert result.counts == counts
    assert result.delta == pytest.approx(-0.2)
    assert result.p_value == pytest.approx(mcnemar_exact_p(counts))
    assert result.ci == newcombe_interval(counts, 0.95)
    assert result.verdict == "regressed"


def test_binary_needs_mcnemar_to_reject_too() -> None:
    # 5 discordant pairs, all the bad way: p = 0.0625, not significant at 5%.
    base, head = table(20, 5, 0, 5)

    result = compare_paired(
        base, head, metric_type="binary", direction="higher_is_better", config=StatsConfig()
    )

    assert result.p_value == pytest.approx(0.0625)
    assert result.verdict == "inconclusive"


def test_binary_improvement() -> None:
    base, head = table(30, 0, 15, 5)

    result = compare_paired(
        base, head, metric_type="binary", direction="higher_is_better", config=StatsConfig()
    )

    assert result.verdict == "improved"


def test_lower_is_better_flips_the_verdict() -> None:
    rng = np.random.default_rng(0)
    base = rng.uniform(1, 2, size=30)
    head = base + rng.uniform(0.1, 0.3, size=30)

    result = compare_paired(
        base,
        head,
        metric_type="continuous",
        direction="lower_is_better",
        config=StatsConfig(min_effect=0.05),
    )
    upward = compare_paired(
        base,
        head,
        metric_type="continuous",
        direction="higher_is_better",
        config=StatsConfig(min_effect=0.05),
    )

    assert result.method == "paired_bootstrap"
    assert result.ci is not None
    assert result.ci.low > 0
    assert result.verdict == "regressed"
    assert upward.verdict == "improved"


def test_effect_below_min_effect_is_inconclusive() -> None:
    base = np.linspace(0.5, 0.9, 40)
    head = base - 0.01

    result = compare_paired(
        base,
        head,
        metric_type="continuous",
        direction="higher_is_better",
        config=StatsConfig(min_effect=0.02),
    )

    assert result.ci is not None
    assert result.ci.high < 0
    assert result.verdict == "inconclusive"
    assert result.required_n == 2


def test_a_vs_a_without_noise_is_inconclusive() -> None:
    values = np.linspace(0, 1, 25)

    result = compare_paired(
        values, values, metric_type="ordinal", direction="higher_is_better", config=StatsConfig()
    )

    assert result.delta == 0
    assert result.verdict == "inconclusive"
    assert result.required_n is None


def test_fewer_than_two_pairs() -> None:
    one = compare_paired(
        [0.2], [0.9], metric_type="continuous", direction="higher_is_better", config=StatsConfig()
    )
    none = compare_paired(
        [], [], metric_type="binary", direction="higher_is_better", config=StatsConfig()
    )

    assert one.verdict == none.verdict == "inconclusive"
    assert one.delta == pytest.approx(0.7)
    assert one.ci is None
    assert one.mde is None
    assert none.n == 0
    assert none.delta is None


def test_binary_with_disagreeing_repetitions_falls_back_to_the_bootstrap() -> None:
    result = compare_paired(
        [1, 0.5, 1, 0],
        [1, 1, 0.5, 0],
        metric_type="binary",
        direction="higher_is_better",
        config=StatsConfig(),
    )

    assert result.method == "paired_bootstrap"
    assert result.counts is None


def test_forced_mcnemar_refuses_proportions() -> None:
    with pytest.raises(MethodError, match="0/1"):
        compare_paired(
            [1, 0.5],
            [1, 1],
            metric_type="binary",
            direction="higher_is_better",
            config=StatsConfig(method="mcnemar"),
        )


def test_forced_bootstrap_applies_to_binary() -> None:
    base, head = table(20, 5, 1, 4)

    result = compare_paired(
        base,
        head,
        metric_type="binary",
        direction="higher_is_better",
        config=StatsConfig(method="paired_bootstrap"),
    )

    assert result.method == "paired_bootstrap"
    assert result.p_value is not None


def test_inconclusive_reports_mde_and_required_n() -> None:
    rng = np.random.default_rng(4)
    base = rng.uniform(0, 1, 20)
    head = base + rng.normal(0, 0.2, 20)

    result = compare_paired(
        base,
        head,
        metric_type="continuous",
        direction="higher_is_better",
        config=StatsConfig(min_effect=0.05),
    )

    assert result.verdict == "inconclusive"
    assert result.mde is not None
    assert result.mde > 0.05
    assert result.required_n is not None
    assert result.required_n > 20


def test_mismatched_lengths_are_refused() -> None:
    with pytest.raises(ValueError, match="same length"):
        compare_paired(
            [1, 2],
            [1],
            metric_type="continuous",
            direction="higher_is_better",
            config=StatsConfig(),
        )


def test_seed_defaults_to_zero_and_makes_results_reproducible() -> None:
    rng = np.random.default_rng(9)
    base, head = rng.normal(size=30), rng.normal(size=30)

    def run(config: StatsConfig) -> object:
        return compare_paired(
            base, head, metric_type="continuous", direction="higher_is_better", config=config
        )

    assert seed_of(StatsConfig()) == DEFAULT_SEED == 0
    assert run(StatsConfig()) == run(StatsConfig(seed=0))
    assert run(StatsConfig(seed=1)) == run(StatsConfig(seed=1))


def test_min_bootstrap_pairs_follows_the_sign_test() -> None:
    assert min_bootstrap_pairs(0.95) == 6
    assert min_bootstrap_pairs(0.99) == 8


@pytest.mark.parametrize("n", [2, 5])
def test_bootstrap_with_too_few_pairs_gives_no_verdict(n: int) -> None:
    """Review regression: equal differences gave a point CI and a definite verdict at n=2."""
    result = compare_paired(
        [1.0] * n,
        [0.0] * n,
        metric_type="binary",
        direction="higher_is_better",
        config=StatsConfig(method="paired_bootstrap"),
    )

    assert result.ci is not None
    assert result.ci.high < 0
    assert result.verdict == "inconclusive"
    assert result.mde is not None


def test_bootstrap_at_the_minimum_gives_a_verdict() -> None:
    result = compare_paired(
        [1.0] * 6,
        [2.0] * 6,
        metric_type="continuous",
        direction="lower_is_better",
        config=StatsConfig(),
    )

    assert result.verdict == "regressed"
