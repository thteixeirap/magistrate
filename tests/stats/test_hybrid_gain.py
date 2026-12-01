"""The gain of the hybrid replay (PRD §11, RUN-11, ADR-0011 D7).

A system of three chained components (Planner 1 call, Coder 3, Reviewer 1), noise per LLM call,
a PR that changes one of them. Live, the head reruns everything and its noise adds to the base's;
hybrid, the components before the change are replayed from the base and only the rest adds noise.
The numbers come from the real paired comparison of the gate, with fixed seeds.
"""

from tests.stats.simulation import simulate_pipeline

N = 20
SIMULATIONS = 200
REVIEWER, PLANNER = 2, 0


def mde(*, hybrid: bool, changed: int) -> float:
    return simulate_pipeline(
        hybrid=hybrid, changed=changed, n=N, effect=0.0, simulations=SIMULATIONS, seed=11
    ).mean_mde


def test_hybrid_at_least_halves_the_mde_when_the_last_component_changes() -> None:
    live = mde(hybrid=False, changed=REVIEWER)
    hybrid = mde(hybrid=True, changed=REVIEWER)

    assert hybrid <= live / 2, f"live {live:.4f} vs hybrid {hybrid:.4f}"


def test_changing_the_first_component_gains_nothing() -> None:
    live = mde(hybrid=False, changed=PLANNER)
    hybrid = mde(hybrid=True, changed=PLANNER)

    assert 0.9 <= live / hybrid <= 1.1, f"live {live:.4f} vs hybrid {hybrid:.4f}"


def test_a_vs_a_in_hybrid_keeps_the_type_i_error_at_most_5_percent() -> None:
    for n in (20, 200):
        rates = simulate_pipeline(
            hybrid=True, changed=REVIEWER, n=n, effect=0.0, simulations=SIMULATIONS, seed=5
        )

        assert rates.regressed <= 0.05, f"n={n}: {rates.regressed:.3f}"
