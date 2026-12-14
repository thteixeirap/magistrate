"""MDE and required number of cases (spec stats, "Efeito mínimo detectável e n necessário")."""

import pytest

from magistrate.stats.power import (
    POWER,
    binary_mde,
    binary_power,
    binary_required_n,
    continuous_mde,
    continuous_power,
    continuous_required_n,
)


def test_binary_power_grows_with_the_effect() -> None:
    powers = [binary_power(100, effect, 0.1, 0.95) for effect in (0.0, 0.05, 0.1, 0.3)]

    assert powers == sorted(powers)
    assert powers[0] < 0.05
    assert powers[-1] > 0.99


def test_binary_power_is_zero_without_pairs_or_discordance() -> None:
    assert binary_power(0, 0.1, 0.1, 0.95) == 0
    assert binary_power(50, 0, 0, 0.95) == 0


def test_binary_mde_reaches_the_power() -> None:
    mde = binary_mde(200, 0.1, 0.95)

    assert binary_power(200, mde, 0.1, 0.95) >= POWER
    assert binary_power(200, mde * 0.9, 0.1, 0.95) < POWER


def test_binary_mde_without_discordance_is_never_zero() -> None:
    assert binary_mde(30, 0.0, 0.95) > 0.2


def test_binary_mde_is_one_when_nothing_is_detectable() -> None:
    assert binary_mde(3, 0.0, 0.95) == 1.0


def test_binary_mde_shrinks_with_n() -> None:
    assert binary_mde(30, 0.1, 0.95) > binary_mde(200, 0.1, 0.95) > binary_mde(2000, 0.1, 0.95)


def test_binary_mde_for_huge_n_uses_the_normal_approximation() -> None:
    assert 0 < binary_mde(1_000_000, 0.1, 0.95) < 0.002


def test_binary_required_n_detects_the_effect() -> None:
    n = binary_required_n(0.05, 0.1, 0.95)

    assert n is not None
    assert binary_power(n, 0.05, 0.1, 0.95) >= POWER
    assert binary_mde(n, 0.1, 0.95) <= 0.05 + 1e-6


def test_binary_required_n_cannot_plan_zero_or_impossible_effects() -> None:
    assert binary_required_n(0, 0.1, 0.95) is None
    assert binary_required_n(0.5, 0.6, 0.95) is None


def test_binary_required_n_for_tiny_effects_uses_the_approximation() -> None:
    n = binary_required_n(0.001, 0.2, 0.95)

    assert n is not None
    assert n > 1_000_000


def test_continuous_mde_follows_the_paired_t() -> None:
    assert continuous_mde(30, 0.1, 0.95) == pytest.approx(0.0535, abs=1e-3)
    assert continuous_mde(30, 0.0, 0.95) == 0


def test_continuous_required_n_is_the_first_n_that_detects() -> None:
    n = continuous_required_n(0.05, 0.2, 0.95)

    assert n is not None
    assert continuous_mde(n, 0.2, 0.95) <= 0.05 < continuous_mde(n - 1, 0.2, 0.95)


def test_continuous_required_n_edges() -> None:
    assert continuous_required_n(0, 0.2, 0.95) is None
    assert continuous_required_n(0.05, 0.0, 0.95) == 2
    assert continuous_required_n(1e-9, 1.0, 0.95) == 100_000_000


def test_binary_mde_when_every_pair_is_noise() -> None:
    """Review regression: noise of 1 made the bisection divide by zero for large n."""
    assert binary_mde(300_000, 1.0, 0.95) == 1.0
    assert binary_mde(100, 1.0, 0.95) == 1.0


def test_binary_required_n_beyond_the_exact_range_is_the_approximation() -> None:
    """Review regression: the doubling search returned an unchecked n past the exact range."""
    n = binary_required_n(0.004, 0.05, 0.95)

    assert n is not None
    assert n > 20_000
    assert binary_mde(n, 0.05, 0.95) <= 0.004 * 1.05


def test_binary_mde_for_large_exact_n_is_fast() -> None:
    import time

    start = time.perf_counter()
    binary_mde(20_000, 0.1, 0.95)
    binary_required_n(0.01, 0.1, 0.95)

    assert time.perf_counter() - start < 5


def test_default_power_is_the_fixed_one() -> None:
    assert continuous_mde(30, 0.1, 0.95) == continuous_mde(30, 0.1, 0.95, POWER)
    assert continuous_required_n(0.05, 0.1, 0.95) == continuous_required_n(0.05, 0.1, 0.95, POWER)
    assert binary_mde(100, 0.1, 0.95) == binary_mde(100, 0.1, 0.95, POWER)
    assert binary_required_n(0.1, 0.1, 0.95) == binary_required_n(0.1, 0.1, 0.95, POWER)


def test_continuous_power_at_the_required_n_reaches_the_power() -> None:
    n = continuous_required_n(0.05, 0.1, 0.95)
    assert n is not None

    assert continuous_power(n, 0.05, 0.1, 0.95) >= POWER
    assert continuous_power(n - 1, 0.05, 0.1, 0.95) < POWER


def test_continuous_power_at_the_mde_is_the_power() -> None:
    mde = continuous_mde(30, 0.1, 0.95)

    assert continuous_power(30, mde, 0.1, 0.95) == pytest.approx(POWER, abs=1e-9)


def test_continuous_power_edge_cases() -> None:
    assert continuous_power(1, 0.05, 0.1, 0.95) == 0
    assert continuous_power(30, 0, 0.1, 0.95) == 0
    assert continuous_power(30, 0.05, 0, 0.95) == 1


def test_higher_power_asks_for_more_cases() -> None:
    assert continuous_required_n(0.05, 0.1, 0.95, 0.9) > continuous_required_n(  # type: ignore[operator]
        0.05, 0.1, 0.95, 0.8
    )
    assert binary_required_n(0.1, 0.1, 0.95, 0.9) > binary_required_n(0.1, 0.1, 0.95, 0.8)  # type: ignore[operator]
    assert binary_mde(100, 0.1, 0.95, 0.9) > binary_mde(100, 0.1, 0.95, 0.8)


def test_binary_power_uses_the_normal_approximation_for_huge_n() -> None:
    n = binary_required_n(0.002, 0.1, 0.95)
    assert n is not None
    assert n > 20_000

    assert binary_power(n, 0.002, 0.1, 0.95) == pytest.approx(POWER, abs=0.02)
    assert binary_power(n // 2, 0.002, 0.1, 0.95) < POWER


def test_binary_power_is_zero_for_an_effect_beyond_the_pairs() -> None:
    # Regression: noise 0.3 and effect 0.9 asked for more bad-way flips than pairs and gave NaN.
    assert binary_power(30, 0.9, 0.3, 0.95) == 0.0
    assert binary_power(30_000, 0.9, 0.3, 0.95) == 0.0
