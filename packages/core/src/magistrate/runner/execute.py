"""Orchestration: every (case, repetition) pair through the target (design D2, ADR-0004).

A fixed pool of workers pulls pairs in dataset order. Each worker runs the whole attempt loop of
a pair (attempt, backoff, attempt), so a backoff keeps its concurrency slot: an overloaded target
does not get more load exactly when it asks to wait. Cancelling `run_cases` cancels the attempts
in flight; the adapters release their processes and connections while unwinding.
"""

import asyncio
import os
import random
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from magistrate.datasets import Suite
from magistrate.metrics.registry import MetricRegistry
from magistrate.metrics.resolve import resolve_metrics
from magistrate.metrics.scoring import score_results
from magistrate.runner.artifact import build_artifact, case_result
from magistrate.runner.clock import Clock, SystemClock
from magistrate.runner.env import resolve_target
from magistrate.runner.ratelimit import TokenBucket
from magistrate.runner.retry import RetryPolicy
from magistrate.runner.targets import Target, create_target
from magistrate.runner.ulid import new_ulid
from magistrate_contracts import (
    Case,
    CaseRequest,
    ExecutionMode,
    InfraErrorKind,
    InfraFailure,
    ProtocolViolation,
    RequestCase,
    RunArtifact,
    RunConfig,
    TargetResult,
)

__all__ = ["PairResult", "ResultCallback", "run_cases", "run_suite"]


@dataclass(frozen=True, slots=True)
class PairResult:
    """The final result of one (case, repetition) pair.

    `result` and `diagnostics` come from the last attempt; `latency_s` is that attempt's
    duration, without the backoff waits. `diagnostics` never goes into `run.json`.
    """

    case_id: str
    repetition: int
    result: TargetResult
    kind: InfraErrorKind | None
    attempts: int
    latency_s: float
    diagnostics: str = ""


ResultCallback = Callable[[PairResult], None]


def _kind(result: TargetResult, *, timed_out: bool) -> InfraErrorKind | None:
    if timed_out:
        return "timeout"
    if isinstance(result, InfraFailure):
        return "infra_failure"
    if isinstance(result, ProtocolViolation):
        return "protocol_violation"
    return None


async def _run_pair(
    request: CaseRequest,
    *,
    target: Target,
    timeout_s: float,
    policy: RetryPolicy,
    bucket: TokenBucket | None,
    clock: Clock,
    rng: random.Random,
    on_failure: ResultCallback | None,
) -> PairResult:
    attempt = 0
    while True:
        attempt += 1
        if bucket is not None:
            await bucket.acquire()
        started = clock.monotonic()
        timed_out = False
        diagnostics = ""
        try:
            async with asyncio.timeout(timeout_s):
                response = await target.attempt(request)
            result = response.result
            diagnostics = response.diagnostics
        except TimeoutError:
            timed_out = True
            result = InfraFailure(f"attempt timed out after {timeout_s:g} s")
        pair = PairResult(
            case_id=request.case.id,
            repetition=request.repetition,
            result=result,
            kind=_kind(result, timed_out=timed_out),
            attempts=attempt,
            latency_s=clock.monotonic() - started,
            diagnostics=diagnostics,
        )
        if pair.kind is not None and on_failure is not None:
            on_failure(pair)
        if not policy.should_retry(result, attempt):
            return pair
        await clock.sleep(policy.delay(attempt, rng))


def _requests(
    cases: Iterable[Case], *, run_id: str, mode: ExecutionMode, repetitions: int
) -> Iterator[CaseRequest]:
    for case in cases:
        request_case = RequestCase.model_validate(case.model_dump())
        for repetition in range(repetitions):
            yield CaseRequest(run_id=run_id, case=request_case, mode=mode, repetition=repetition)


async def run_cases(
    cases: Sequence[Case],
    *,
    target: Target,
    run_config: RunConfig,
    run_id: str,
    mode: ExecutionMode,
    clock: Clock,
    rng: random.Random,
    on_result: ResultCallback | None = None,
    on_failure: ResultCallback | None = None,
) -> list[PairResult]:
    """Run every pair through a prepared `target`; one result per pair, in completion order.

    `on_failure` is called for every failed attempt (`attempts` is its number), `on_result`
    once per pair with its final result.
    """
    pending = _requests(cases, run_id=run_id, mode=mode, repetitions=run_config.repetitions)
    policy = RetryPolicy(run_config.retries)
    bucket = (
        TokenBucket(run_config.rate_limit_per_s, clock)
        if run_config.rate_limit_per_s is not None
        else None
    )
    results: list[PairResult] = []

    async def worker() -> None:
        # A single event loop: `next` on the shared iterator never races.
        for request in pending:
            result = await _run_pair(
                request,
                target=target,
                timeout_s=run_config.timeout_s,
                policy=policy,
                bucket=bucket,
                clock=clock,
                rng=rng,
                on_failure=on_failure,
            )
            results.append(result)
            if on_result is not None:
                on_result(result)

    workers = min(run_config.concurrency, len(cases) * run_config.repetitions)
    async with asyncio.TaskGroup() as group:
        for _ in range(workers):
            group.create_task(worker())
    return results


TargetFactory = Callable[[Suite, Mapping[str, str]], Target]


def _default_target(suite: Suite, environ: Mapping[str, str]) -> Target:
    resolved = resolve_target(suite.config.target, environ)
    return create_target(
        resolved, suite.root, concurrency=suite.config.run.concurrency, environ=environ
    )


async def run_suite(
    suite: Suite,
    *,
    environ: Mapping[str, str] | None = None,
    clock: Clock | None = None,
    rng: random.Random | None = None,
    target_factory: TargetFactory = _default_target,
    registry: MetricRegistry | None = None,
    on_start: Callable[[str, datetime], None] | None = None,
    on_result: ResultCallback | None = None,
    on_failure: ResultCallback | None = None,
) -> RunArtifact:
    """Resolve the metrics, prepare the target, run every pair, score and build the artifact.

    Raises `MetricConfigError` before the target is even created, and `InterpolationError` or
    `TargetSetupError` before the first case. When cancelled, nothing is returned and the
    target is closed.
    """
    metrics = resolve_metrics(
        suite.config, config_path=suite.config_path, root=suite.root, registry=registry
    )
    environ = dict(os.environ) if environ is None else environ
    clock = clock or SystemClock()
    rng = rng or random.Random()  # noqa: S311 - jitter and ULID randomness, not secrets
    target = target_factory(suite, environ)
    try:
        await target.prepare()
        created_at = clock.now_utc()
        started = clock.monotonic()
        run_id = new_ulid(created_at, rng)
        if on_start is not None:
            on_start(run_id, created_at)
        results = await run_cases(
            suite.dataset.cases,
            target=target,
            run_config=suite.config.run,
            run_id=run_id,
            mode=suite.config.target.mode,
            clock=clock,
            rng=rng,
            on_result=on_result,
            on_failure=on_failure,
        )
        duration_s = clock.monotonic() - started
    finally:
        await target.aclose()
    # Scored only after every pair ran: the same function rescoring a stored run uses.
    scored = await score_results(
        [case_result(pair) for pair in results],
        {case.id: case for case in suite.dataset.cases},
        metrics,
    )
    return build_artifact(
        run_id=run_id,
        created_at=created_at,
        config=suite.config,
        dataset_hash=suite.dataset.hash,
        results=scored,
        metrics={metric.name: metric.definition for metric in metrics},
        duration_s=duration_s,
    )
