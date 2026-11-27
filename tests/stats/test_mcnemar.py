"""Exact McNemar and Newcombe interval (spec stats, "Comparação pareada por caso")."""

import pytest
from hypothesis import given
from hypothesis import strategies as st
from scipy.stats import binom

from magistrate.stats.mcnemar import PairedCounts, mcnemar_exact_p, newcombe_interval


def test_counts() -> None:
    counts = PairedCounts(both=36, base_only=12, head_only=2, neither=0)

    assert counts.n == 50
    assert counts.discordant == 14
    assert counts.difference == pytest.approx(-0.2)


def test_exact_p_is_the_two_sided_binomial_test() -> None:
    counts = PairedCounts(both=36, base_only=12, head_only=2, neither=0)

    assert mcnemar_exact_p(counts) == pytest.approx(2 * binom.cdf(2, 14, 0.5))


def test_exact_p_without_discordant_pairs_is_one() -> None:
    assert mcnemar_exact_p(PairedCounts(10, 0, 0, 5)) == 1.0


def test_newcombe_interval_contains_the_difference_and_excludes_zero() -> None:
    interval = newcombe_interval(PairedCounts(36, 12, 2, 0), 0.95)

    assert interval.low < -0.2 < interval.high < 0
    assert interval.low == pytest.approx(-0.3404, abs=1e-4)
    assert interval.high == pytest.approx(-0.0569, abs=1e-4)


def test_newcombe_interval_without_discordance_contains_zero() -> None:
    interval = newcombe_interval(PairedCounts(25, 0, 0, 5), 0.95)

    assert interval.low < 0 < interval.high


counts = st.builds(
    PairedCounts,
    st.integers(0, 40),
    st.integers(0, 40),
    st.integers(0, 40),
    st.integers(0, 40),
).filter(lambda table: table.n > 0)


@given(counts)
def test_swapping_base_and_head_negates_the_interval(table: PairedCounts) -> None:
    swapped = PairedCounts(table.both, table.head_only, table.base_only, table.neither)

    interval = newcombe_interval(table, 0.95)
    mirrored = newcombe_interval(swapped, 0.95)

    assert -1 <= interval.low <= table.difference <= interval.high <= 1
    assert mirrored.low == pytest.approx(-interval.high, abs=1e-9)
    assert mirrored.high == pytest.approx(-interval.low, abs=1e-9)
    assert mcnemar_exact_p(swapped) == pytest.approx(mcnemar_exact_p(table))
