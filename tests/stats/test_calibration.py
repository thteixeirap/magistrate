"""Calibration of the gate by simulation, at n=30 and n=200 (STA-09, PRD §11, ADR-0007).

The scenarios live in `simulation.py`; the rates below are deterministic (fixed seeds), so a
failure here means the statistics changed, never bad luck.
"""

import pytest

from tests.stats.simulation import simulate

SIMULATIONS = 400


@pytest.mark.parametrize("n", [30, 200])
@pytest.mark.parametrize("metric", ["continuous", "binary"])
def test_a_vs_a_false_positive_rate_is_at_most_5_percent(metric: str, n: int) -> None:
    rates = simulate(metric, n, 0.0, SIMULATIONS, seed=n)

    assert rates.regressed <= 0.05


def test_5pp_regression_is_detected_at_n_200() -> None:
    rates = simulate("continuous", 200, 0.05, SIMULATIONS, seed=200)

    assert rates.regressed >= 0.95
    assert rates.improved == 0


def test_binary_5pp_at_n_200_is_reported_with_an_honest_mde() -> None:
    """Not a §11 target: with 10% flaky cases a binary metric cannot reach 95% (ADR-0007)."""
    rates = simulate("binary", 200, 0.05, SIMULATIONS, seed=201)

    assert rates.improved == 0
    assert rates.mean_mde > 0.05
    assert 0.2 <= rates.regressed <= 0.8


@pytest.mark.parametrize("metric", ["continuous", "binary"])
def test_regression_of_the_reported_mde_is_detected_at_n_30(metric: str) -> None:
    reported = simulate(metric, 30, 0.0, 100, seed=30).mean_mde

    rates = simulate(metric, 30, reported, SIMULATIONS, seed=31)

    # The MDE is defined at 80% power; 70% leaves room for the clipping of the scenario.
    assert 0.7 <= rates.regressed <= 0.95


@pytest.mark.parametrize("effect", [0.02, 0.05, 0.1])
@pytest.mark.parametrize("metric", ["continuous", "binary"])
def test_regression_is_never_improved_at_n_30(metric: str, effect: float) -> None:
    rates = simulate(metric, 30, effect, SIMULATIONS, seed=32)

    assert rates.improved <= 0.01
