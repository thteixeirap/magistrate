"""Orchestration: pairs, concurrency, retries, timeout and rate limit (design D2, D3)."""

import asyncio
import random
import time
from collections.abc import Sequence

import pytest

from magistrate.runner.clock import Clock, SystemClock
from magistrate.runner.execute import PairResult, run_cases
from magistrate.runner.retry import RetryPolicy
from magistrate.runner.targets import TargetResponse
from magistrate_contracts import (
    Case,
    CaseError,
    CaseOutcome,
    CaseRequest,
    Executed,
    ExecutionMode,
    InfraFailure,
    ProtocolViolation,
    RunConfig,
    TargetResult,
)
from tests.contracts.helpers import VALID_ULID
from tests.runner.helpers import FakeClock, FakeTarget, Script, echo, make_cases


def run(
    cases: Sequence[Case],
    target: FakeTarget,
    *,
    clock: Clock | None = None,
    seed: int = 0,
    mode: ExecutionMode = ExecutionMode.LIVE,
    **run_config: object,
) -> list[PairResult]:
    return asyncio.run(
        run_cases(
            cases,
            target=target,
            run_config=RunConfig.model_validate(run_config),
            run_id=VALID_ULID,
            mode=mode,
            clock=clock or FakeClock(),
            rng=random.Random(seed),
        )
    )


def by_pair(results: list[PairResult]) -> dict[tuple[str, int], PairResult]:
    return {(result.case_id, result.repetition): result for result in results}


def failing(*, until: int | None = None, cases: set[str] | None = None) -> Script:
    """Infrastructure failure on attempts before `until` (always, if `None`)."""

    def script(request: CaseRequest, attempt: int) -> TargetResult:
        if cases is not None and request.case.id not in cases:
            return echo(request, attempt)
        if until is None or attempt < until:
            return InfraFailure("target exited with code 1", exit_code=1)
        return echo(request, attempt)

    return script


# ------------------------------------------------------------------ pairs


def test_every_case_and_repetition_runs_once_with_the_same_run_id() -> None:
    target = FakeTarget()

    results = run(make_cases(3), target, repetitions=2)

    assert sorted((r.case.id, r.repetition) for r in target.requests) == [
        (f"c{i}", rep) for i in range(3) for rep in range(2)
    ]
    assert {request.run_id for request in target.requests} == {VALID_ULID}
    assert len(results) == 6
    assert all(isinstance(result.result, Executed) for result in results)


def test_mode_is_passed_to_every_request() -> None:
    target = FakeTarget()

    run(make_cases(3), target, mode=ExecutionMode.REPLAY)

    assert {request.mode for request in target.requests} == {ExecutionMode.REPLAY}


def test_case_reaches_the_target_as_in_the_dataset() -> None:
    case = Case.model_validate(
        {"id": "fizz", "input": {"fixture": "fixtures/fizzbuzz-py"}, "tags": ["py"]}
    )
    target = FakeTarget()

    run([case], target)

    [request] = target.requests
    assert request.case.input == {"fixture": "fixtures/fizzbuzz-py"}
    assert request.case.tags == ["py"]


def test_one_broken_case_does_not_stop_the_run() -> None:
    target = FakeTarget(failing(cases={"c3"}))

    results = by_pair(run(make_cases(10), target, retries=2))

    assert len(results) == 10
    broken = results[("c3", 0)]
    assert isinstance(broken.result, InfraFailure)
    assert broken.attempts == 3
    assert broken.kind == "infra_failure"
    assert sum(isinstance(result.result, Executed) for result in results.values()) == 9


def test_no_cases_means_no_results() -> None:
    assert run([], FakeTarget()) == []


# ------------------------------------------------------------------ concurrency


def test_concurrency_limit_is_respected_and_reached() -> None:
    target = FakeTarget(delay_s=0.05)

    started = time.monotonic()
    results = run(make_cases(50), target, clock=SystemClock(), concurrency=8)
    elapsed = time.monotonic() - started

    assert len(results) == 50
    assert target.peak == 8
    assert elapsed < 50 * 0.05 / 2


def test_concurrency_one_never_overlaps() -> None:
    target = FakeTarget(delay_s=0.005)

    run(make_cases(10), target, clock=SystemClock(), concurrency=1)

    assert target.peak == 1


# ------------------------------------------------------------------ retries


def test_transient_failure_is_retried_until_success() -> None:
    target = FakeTarget(failing(until=3))

    [result] = run(make_cases(1), target, retries=2)

    assert isinstance(result.result, Executed)
    assert result.attempts == 3
    assert result.kind is None


def test_exhausted_attempts_keep_the_last_failure() -> None:
    target = FakeTarget(failing())

    [result] = run(make_cases(1), target, retries=2)

    assert target.attempts[("c0", 0)] == 3
    assert isinstance(result.result, InfraFailure)
    assert result.result.exit_code == 1
    assert result.attempts == 3
    assert result.kind == "infra_failure"


def test_no_retries() -> None:
    target = FakeTarget(failing())

    [result] = run(make_cases(1), target, retries=0)

    assert target.attempts[("c0", 0)] == 1
    assert result.attempts == 1


def test_waits_between_attempts_follow_the_backoff() -> None:
    clock = FakeClock()
    target = FakeTarget(failing())

    run(make_cases(1), target, clock=clock, seed=42, retries=3)

    assert len(clock.sleeps) == 3
    for failed_attempt, wait in enumerate(clock.sleeps, start=1):
        assert 0 <= wait <= 2 ** (failed_attempt - 1)
    policy = RetryPolicy(3)
    rng = random.Random(42)
    assert clock.sleeps == [policy.delay(n, rng) for n in (1, 2, 3)]


def test_agent_error_is_executed_without_retry() -> None:
    def script(request: CaseRequest, attempt: int) -> TargetResult:
        error = CaseError(type="max_iterations", message="gave up after 10 iterations")
        return Executed(CaseOutcome(case_id=request.case.id, error=error))

    target = FakeTarget(script)

    [result] = run(make_cases(1), target, retries=2)

    assert target.attempts[("c0", 0)] == 1
    assert isinstance(result.result, Executed)
    assert result.result.outcome.error is not None
    assert result.kind is None


def test_protocol_violation_is_not_retried() -> None:
    target = FakeTarget(lambda request, attempt: ProtocolViolation("stdout is not JSON"))

    [result] = run(make_cases(1), target, retries=2)

    assert target.attempts[("c0", 0)] == 1
    assert result.kind == "protocol_violation"


# ------------------------------------------------------------------ timeout and rate limit


def test_timeout_is_a_retryable_failure_of_kind_timeout() -> None:
    target = FakeTarget(delay_s=5)

    [result] = run(make_cases(1), target, clock=SystemClock(), timeout_s=0.05, retries=1)

    assert target.attempts[("c0", 0)] == 2
    assert isinstance(result.result, InfraFailure)
    assert result.result.detail == "attempt timed out after 0.05 s"
    assert result.kind == "timeout"
    assert result.latency_s < 1


def test_latency_is_the_last_attempt_without_waits() -> None:
    clock = FakeClock()

    class TimedTarget(FakeTarget):
        async def attempt(self, request: CaseRequest) -> TargetResponse:
            clock.now += 0.25  # each attempt "takes" 250 ms on the fake clock
            return await super().attempt(request)

    target = TimedTarget(failing(until=2))

    [result] = run(make_cases(1), target, clock=clock, retries=2)

    assert result.latency_s == pytest.approx(0.25)
    assert clock.sleeps  # there was a backoff, and it is not in the latency


def test_rate_limit_spreads_the_starts() -> None:
    clock = FakeClock()
    target = FakeTarget()

    results = run(make_cases(20), target, clock=clock, concurrency=20, rate_limit_per_s=5)

    assert len(results) == 20
    # 5 start at once (the burst), the other 15 at 5 per second.
    assert clock.monotonic() >= 3 - 1e-9


def test_retries_also_take_rate_limit_tokens() -> None:
    clock = FakeClock()
    target = FakeTarget(failing(until=2))

    run(make_cases(1), target, clock=clock, retries=1, rate_limit_per_s=1)

    # Burst of 1: after a backoff of b seconds, the retry still waits 1 - b for its token.
    backoff, token_wait = clock.sleeps
    assert backoff < 1
    assert token_wait == pytest.approx(1 - backoff)


def test_every_failed_attempt_is_reported() -> None:
    failures: list[PairResult] = []
    target = FakeTarget(failing(until=3))

    asyncio.run(
        run_cases(
            make_cases(1),
            target=target,
            run_config=RunConfig(retries=2),
            run_id=VALID_ULID,
            mode=ExecutionMode.LIVE,
            clock=FakeClock(),
            rng=random.Random(0),
            on_failure=failures.append,
        )
    )

    assert [failure.attempts for failure in failures] == [1, 2]
    assert {failure.kind for failure in failures} == {"infra_failure"}
