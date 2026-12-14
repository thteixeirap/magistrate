"""Reference scenarios of the gate calibration (STA-09, ADR-0007, design D10).

Each scenario draws a fresh dataset per simulation, runs the base and the head over it and
compares them with the real `compare_paired`. A regression of `effect` is injected only in
the head. Everything is seeded, so the rates are the same on every run of the suite.
"""

from collections import Counter
from dataclasses import dataclass

import numpy as np

from magistrate.ab import Variant, compare_variants
from magistrate.stats.compare import MetricComparison, compare_paired
from magistrate_contracts import StatsConfig
from tests.stats.runs import make_run

# 2000 replicates keep the BCa quantiles stable at the 2.5% tails and the suite fast.
CALIBRATION_STATS = StatsConfig(resamples=2000, confidence=0.95, min_effect=0, seed=1)

CONTINUOUS_NOISE = 0.1
"""Per-run noise of the reference continuous metric (a score in [0, 1])."""
FLAKY_SHARE = 0.1
"""Share of cases whose binary outcome is a coin with p ~ U(0.2, 0.8)."""


@dataclass(frozen=True, slots=True)
class Rates:
    regressed: float
    improved: float
    inconclusive: float
    mean_mde: float


def _continuous(rng: np.random.Generator, n: int, effect: float) -> tuple[np.ndarray, np.ndarray]:
    truth = rng.beta(5, 2, n)
    base = np.clip(truth + rng.normal(0, CONTINUOUS_NOISE, n), 0, 1)
    head = np.clip(truth - effect + rng.normal(0, CONTINUOUS_NOISE, n), 0, 1)
    return base, head


def _binary(rng: np.random.Generator, n: int, effect: float) -> tuple[np.ndarray, np.ndarray]:
    stable = rng.random(n) >= FLAKY_SHARE
    passing = rng.random(n) < 0.75
    p = np.where(stable, np.where(passing, 0.99, 0.01), rng.uniform(0.2, 0.8, n))
    broken = rng.random(n) < effect / p.mean()
    p_head = np.where(broken, 0.0, p)
    base = (rng.random(n) < p).astype(np.float64)
    head = (rng.random(n) < p_head).astype(np.float64)
    return base, head


SCENARIOS = {"continuous": _continuous, "binary": _binary}


def simulate(metric: str, n: int, effect: float, simulations: int, *, seed: int) -> Rates:
    """Verdict rates over `simulations` comparisons of a regression of `effect`."""
    rng = np.random.default_rng(seed)
    draw = SCENARIOS[metric]
    verdicts: Counter[str] = Counter()
    mdes = []
    for _ in range(simulations):
        base, head = draw(rng, n, effect)
        result: MetricComparison = compare_paired(
            base,
            head,
            metric_type="binary" if metric == "binary" else "continuous",
            direction="higher_is_better",
            config=CALIBRATION_STATS,
        )
        verdicts[result.verdict] += 1
        mdes.append(result.mde if result.mde is not None else np.nan)
    return Rates(
        regressed=verdicts["regressed"] / simulations,
        improved=verdicts["improved"] / simulations,
        inconclusive=verdicts["inconclusive"] / simulations,
        mean_mde=float(np.nanmean(mdes)),
    )


# --- hybrid replay gain (RUN-11, ADR-0011 D7)

PIPELINE_CALLS = (1, 3, 1)
"""LLM calls of each component of the simulated system: Planner, Coder (its `iterations`),
Reviewer. The noise of a component is the sum of the noises of its calls."""
CALL_NOISE = 0.04
"""Standard deviation of the score noise added by one LLM call."""


def _pipeline(
    rng: np.random.Generator, n: int, effect: float, *, changed: int, hybrid: bool
) -> tuple[np.ndarray, np.ndarray]:
    """Base and head scores of a system of chained components, `changed` being the one the PR
    touched. Live, the head draws every component's noise again; hybrid, it reuses the base's
    noise of the components before `changed` (they are replayed, not rerun)."""
    truth = rng.beta(5, 2, n)
    sigmas = [CALL_NOISE * np.sqrt(calls) for calls in PIPELINE_CALLS]
    base_parts = [rng.normal(0, sigma, n) for sigma in sigmas]
    head_parts = [
        base_parts[i] if hybrid and i < changed else rng.normal(0, sigma, n)
        for i, sigma in enumerate(sigmas)
    ]
    base = np.clip(truth + sum(base_parts), 0, 1)
    head = np.clip(truth - effect + sum(head_parts), 0, 1)
    return base, head


def simulate_pipeline(
    *, hybrid: bool, changed: int, n: int, effect: float, simulations: int, seed: int
) -> Rates:
    """Verdict rates of the head of the 3-component system, live or hybrid."""
    rng = np.random.default_rng(seed)
    verdicts: Counter[str] = Counter()
    mdes = []
    for _ in range(simulations):
        base, head = _pipeline(rng, n, effect, changed=changed, hybrid=hybrid)
        result = compare_paired(
            base,
            head,
            metric_type="continuous",
            direction="higher_is_better",
            config=CALIBRATION_STATS,
        )
        verdicts[result.verdict] += 1
        mdes.append(result.mde if result.mde is not None else np.nan)
    return Rates(
        regressed=verdicts["regressed"] / simulations,
        improved=verdicts["improved"] / simulations,
        inconclusive=verdicts["inconclusive"] / simulations,
        mean_mde=float(np.nanmean(mdes)),
    )


# --- A/B of N variants with Holm (STA-07, ADR-0017)


def simulate_family(
    *, simulations: int, n: int, seed: int, variants: int = 3
) -> tuple[float, float]:
    """Family-wise error of an A/A/A, as `(with Holm, without correction)`.

    The share of simulations in which any pair of `variants` identical systems gets an
    `improved` or `regressed` verdict (continuous metric), with the Holm-corrected verdicts of
    `compare_variants` and with the raw p-value below alpha on any pair."""
    rng = np.random.default_rng(seed)
    errors = 0
    uncorrected = 0
    for _ in range(simulations):
        truth = rng.beta(5, 2, n)
        runs = []
        for index in range(variants):
            scores = np.clip(truth + rng.normal(0, CONTINUOUS_NOISE, n), 0, 1)
            runs.append(
                make_run(
                    f"01M8EM30PKJ6Q6ADRG6YM7K9{index:02d}",
                    {f"c{i}": {"m": [float(score)]} for i, score in enumerate(scores)},
                )
            )
        result = compare_variants(
            [Variant(f"v{index}", run) for index, run in enumerate(runs)], CALIBRATION_STATS
        )
        if any(
            pair.verdict in ("improved", "regressed")
            for metric in result.metrics
            for pair in metric.pairs
        ):
            errors += 1
        if any(
            pair.p_value is not None and pair.p_value < 1 - CALIBRATION_STATS.confidence
            for metric in result.metrics
            for pair in metric.pairs
        ):
            uncorrected += 1
    return errors / simulations, uncorrected / simulations
