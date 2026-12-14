"""Wilson and BCa intervals (spec stats, "Intervalo de confiança da média")."""

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from magistrate.stats.intervals import bca_mean_interval, wilson_interval
from magistrate.stats.summary import mean_interval
from magistrate_contracts import StatsConfig


def test_wilson_matches_the_published_interval() -> None:
    interval = wilson_interval(8, 10, 0.95)

    assert interval.low == pytest.approx(0.4902, abs=1e-4)
    assert interval.high == pytest.approx(0.9433, abs=1e-4)


def test_wilson_stays_inside_zero_and_one() -> None:
    assert wilson_interval(0, 5, 0.95).low == 0
    assert wilson_interval(5, 5, 0.95).high == 1


def test_wilson_needs_a_trial() -> None:
    with pytest.raises(ValueError, match="at least one trial"):
        wilson_interval(0, 0, 0.95)


def test_bca_needs_two_cases() -> None:
    with pytest.raises(ValueError, match="at least two cases"):
        bca_mean_interval(
            np.array([1.0]), confidence=0.95, resamples=100, rng=np.random.default_rng(0)
        )


def test_bca_of_constant_values_is_a_point() -> None:
    interval = bca_mean_interval(
        np.full(10, 0.3), confidence=0.95, resamples=100, rng=np.random.default_rng(0)
    )

    assert interval.low == interval.high == pytest.approx(0.3)


def test_bca_is_reproducible_with_the_same_seed() -> None:
    values = np.random.default_rng(1).normal(size=40)

    def run() -> tuple[float, float]:
        interval = bca_mean_interval(
            values, confidence=0.95, resamples=2000, rng=np.random.default_rng(7)
        )
        return interval.low, interval.high

    assert run() == run()


def test_bca_covers_a_known_mean_close_to_nominal() -> None:
    rng = np.random.default_rng(3)
    hits = 0
    simulations = 300
    for _ in range(simulations):
        values = rng.normal(loc=1.0, scale=1.0, size=60)
        interval = bca_mean_interval(values, confidence=0.95, resamples=1000, rng=rng)
        hits += interval.low <= 1.0 <= interval.high

    assert 0.9 <= hits / simulations <= 0.99


def test_bca_draws_in_blocks_for_many_cases() -> None:
    values = np.random.default_rng(2).normal(size=5000)

    interval = bca_mean_interval(
        values, confidence=0.95, resamples=500, rng=np.random.default_rng(0)
    )

    assert interval.low < values.mean() < interval.high


samples = st.lists(
    st.floats(min_value=-100, max_value=100, allow_nan=False), min_size=2, max_size=30
)


@settings(max_examples=40, deadline=None)
@given(samples)
def test_bca_contains_the_mean_and_mirrors_when_negated(values: list[float]) -> None:
    array = np.array(values)
    interval = bca_mean_interval(array, confidence=0.9, resamples=300, rng=np.random.default_rng(5))
    mirrored = bca_mean_interval(
        -array, confidence=0.9, resamples=300, rng=np.random.default_rng(5)
    )

    assert interval.low <= array.mean() <= interval.high
    assert mirrored.low == pytest.approx(-interval.high, abs=1e-6)
    assert mirrored.high == pytest.approx(-interval.low, abs=1e-6)


def test_mean_interval_picks_wilson_for_binary_zero_one() -> None:
    interval = mean_interval([1] * 8 + [0] * 2, "binary", StatsConfig())

    assert interval is not None
    assert interval.low == pytest.approx(0.4902, abs=1e-4)


def test_mean_interval_bootstraps_binary_with_disagreeing_repetitions() -> None:
    interval = mean_interval([0.5, 1, 0, 1, 0.5], "binary", StatsConfig(seed=1))

    assert interval is not None
    assert interval != mean_interval([0.5, 1, 0, 1, 0.5], "binary", StatsConfig(seed=2))


def test_mean_interval_is_none_without_enough_cases() -> None:
    assert mean_interval([], "continuous", StatsConfig()) is None
    assert mean_interval([0.4], "continuous", StatsConfig()) is None
    assert mean_interval([1], "binary", StatsConfig()) is not None


def test_mean_interval_defaults_to_a_fixed_seed() -> None:
    values = [0.1, 0.5, 0.9, 0.3, 0.7, 0.2]

    assert mean_interval(values, "continuous", StatsConfig()) == mean_interval(
        values, "continuous", StatsConfig(seed=0)
    )
