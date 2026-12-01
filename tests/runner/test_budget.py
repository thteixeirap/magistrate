"""The cost budget of a run (NFR-03, CI-05, ADR-0012 D5)."""

import asyncio
import random
from pathlib import Path

import pytest

from magistrate.runner.budget import Budget, BudgetExceeded, effective_limit, estimate_cost
from magistrate.runner.cache import FileResponseCache
from magistrate.runner.execute import run_suite
from magistrate.runner.journal import journal_path, read_journal
from magistrate_contracts import CaseOutcome, CaseResult, RunArtifact, Usage
from tests.runner.helpers import (
    FakeClock,
    FakeTarget,
    costing,
    fake_factory,
    make_cases,
    make_suite,
)


def test_effective_limit_is_the_lower() -> None:
    assert effective_limit(5, 0.3) == 0.3
    assert effective_limit(0.2, 1) == 0.2
    assert effective_limit(None, 2) == 2
    assert effective_limit(3, None) == 3
    assert effective_limit(None, None) is None


def test_budget_counts_and_flags_the_first_report() -> None:
    budget = Budget(1.0)
    budget.add(None)
    before = budget.reported
    budget.add(0.4)
    budget.add(0.6)  # equal to the limit is not over it
    assert before is False
    assert budget.reported is True
    with pytest.raises(BudgetExceeded) as excinfo:
        budget.add(0.1)
    assert excinfo.value.spent == pytest.approx(1.1)
    assert excinfo.value.limit == 1.0


def test_budget_without_a_limit_only_counts() -> None:
    budget = Budget()
    budget.add(100.0)
    assert budget.spent == 100.0


def result(cost: float | None) -> CaseResult:
    return CaseResult(
        case_id="a",
        repetition=0,
        outcome=CaseOutcome(case_id="a", output={}, usage=Usage(cost_usd=cost)),
        latency_ms=1,
    )


def test_estimate_is_the_mean_per_result_times_pairs() -> None:
    reference = [result(0.3), result(0.1), result(None), result(0.6)]

    assert estimate_cost(reference, 10) == pytest.approx(2.5)
    assert estimate_cost([], 10) is None


def execute(
    target: FakeTarget,
    *,
    limit: float | None,
    config_limit: float | None = None,
    pairs: int = 20,
    runs_dir: Path | None = None,
    cache: FileResponseCache | None = None,
) -> RunArtifact:
    run: dict[str, object] = {"concurrency": 1}
    if config_limit is not None:
        run["max_cost_usd"] = config_limit
    suite = make_suite(make_cases(pairs), run=run)
    return asyncio.run(
        run_suite(
            suite,
            environ={},
            clock=FakeClock(),
            rng=random.Random(0),
            target_factory=fake_factory(target),
            budget=Budget(effective_limit(suite.config.run.max_cost_usd, limit)),
            runs_dir=runs_dir,
            cache=cache,
            target_version="v1" if cache else None,
        )
    )


def test_budget_exceeded_stops_after_three_calls(tmp_path: Path) -> None:
    target = FakeTarget(costing(0.2))

    with pytest.raises(BudgetExceeded) as excinfo:
        execute(target, limit=0.5, runs_dir=tmp_path)

    assert len(target.requests) == 3
    assert excinfo.value.spent == pytest.approx(0.6)
    assert excinfo.value.limit == 0.5
    [directory] = list(tmp_path.iterdir())
    state = read_journal(journal_path(tmp_path, directory.name))
    assert len(state.results) == 3  # the pair that went over is already there
    assert target.closed


def test_config_limit_applies_without_a_request() -> None:
    target = FakeTarget(costing(0.2))

    with pytest.raises(BudgetExceeded):
        execute(target, limit=None, config_limit=0.5)

    assert len(target.requests) == 3


def test_the_lower_limit_wins() -> None:
    target = FakeTarget(costing(0.2))

    with pytest.raises(BudgetExceeded) as excinfo:
        execute(target, limit=0.3, config_limit=5)

    assert excinfo.value.limit == 0.3
    assert len(target.requests) == 2


def test_cached_pairs_do_not_count(tmp_path: Path) -> None:
    cache = FileResponseCache(tmp_path)
    execute(FakeTarget(costing(0.01)), limit=None, pairs=5, cache=cache)
    target = FakeTarget(costing(0.2))

    artifact = execute(target, limit=0.05, pairs=5, cache=cache)

    assert target.requests == []
    assert len(artifact.cases) == 5


def test_within_the_limit_the_run_finishes() -> None:
    artifact = execute(FakeTarget(costing(0.2)), limit=10, pairs=5)

    assert artifact.totals.cost_usd == pytest.approx(1.0)


def test_unreported_cost_never_stops_the_run() -> None:
    budget = Budget(0.001)
    target = FakeTarget()
    suite = make_suite(make_cases(5))

    asyncio.run(
        run_suite(
            suite,
            environ={},
            clock=FakeClock(),
            rng=random.Random(0),
            target_factory=fake_factory(target),
            budget=budget,
        )
    )

    assert budget.reported is False
    assert len(target.requests) == 5
