"""Holm-Bonferroni adjustment (spec ab-testing, "Correção de Holm-Bonferroni por métrica")."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from magistrate.stats.multiple import holm_adjust, holm_levels


def test_holm_adjust_of_the_spec_scenario() -> None:
    assert holm_adjust([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])


def test_a_single_p_value_is_unchanged() -> None:
    assert holm_adjust([0.2]) == [0.2]
    assert holm_levels([0.2], 0.95) == pytest.approx([0.95])


def test_empty_family() -> None:
    assert holm_adjust([]) == []
    assert holm_levels([], 0.95) == []


def test_ties_follow_the_input_order() -> None:
    assert holm_adjust([0.02, 0.02, 0.5]) == pytest.approx([0.06, 0.06, 0.5])
    assert holm_levels([0.02, 0.02, 0.5], 0.95) == pytest.approx([1 - 0.05 / 3, 1 - 0.05 / 2, 0.95])


def test_levels_follow_the_steps() -> None:
    assert holm_levels([0.01, 0.04, 0.03], 0.95) == pytest.approx(
        [1 - 0.05 / 3, 0.95, 1 - 0.05 / 2]
    )


def test_adjusted_is_capped_at_one() -> None:
    assert holm_adjust([0.6, 0.9]) == [1.0, 1.0]


@given(st.lists(st.floats(min_value=0, max_value=1), max_size=12))
def test_adjusted_never_shrinks_and_keeps_the_order(p_values: list[float]) -> None:
    adjusted = holm_adjust(p_values)

    assert len(adjusted) == len(p_values)
    assert all(p <= a <= 1 for p, a in zip(p_values, adjusted, strict=True))
    for i, p_i in enumerate(p_values):
        for j, p_j in enumerate(p_values):
            if p_i < p_j:
                assert adjusted[i] <= adjusted[j]
