"""Sign-flip randomization test (spec stats, "Teste de aleatorização pareado")."""

import math

import numpy as np
import pytest

from magistrate.stats.randomization import sign_flip_p_value


def p_of(values: np.ndarray, seed: int = 1, resamples: int = 2000) -> float:
    return sign_flip_p_value(values, resamples=resamples, rng=np.random.default_rng(seed))


def test_no_difference_gives_one() -> None:
    assert p_of(np.zeros(30)) == 1.0
    assert p_of(np.array([])) == 1.0


def test_clear_difference_is_below_one_in_a_thousand() -> None:
    values = np.random.default_rng(3).uniform(0.05, 0.2, 30)

    assert p_of(values) < 0.001


def test_p_value_is_reproducible_and_never_zero() -> None:
    values = np.random.default_rng(4).normal(0.05, 0.2, 30)

    assert p_of(values) == p_of(values)
    assert p_of(np.full(30, 0.3)) == 1 / 2001


def test_blocks_do_not_change_the_result(monkeypatch: pytest.MonkeyPatch) -> None:
    values = np.random.default_rng(5).normal(0.05, 0.2, 30)
    whole = p_of(values)

    monkeypatch.setattr("magistrate.stats.randomization._BLOCK_CELLS", 30 * 7)

    assert p_of(values) == whole


def test_symmetric_differences_are_valid_in_a_a() -> None:
    rng = np.random.default_rng(11)
    simulations = 1000
    rejected = 0
    for _ in range(simulations):
        truth = rng.beta(5, 2, 30)
        base = np.clip(truth + rng.normal(0, 0.1, 30), 0, 1)
        head = np.clip(truth + rng.normal(0, 0.1, 30), 0, 1)
        rejected += p_of(head - base, seed=int(rng.integers(1 << 30))) < 0.05

    tolerance = 0.05 + 2 * math.sqrt(0.05 * 0.95 / simulations)
    assert rejected / simulations <= tolerance
