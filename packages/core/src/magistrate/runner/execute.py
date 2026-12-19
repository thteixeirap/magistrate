"""Orchestration: every (case, repetition) pair through the target (design D2, ADR-0004).

A fixed pool of workers pulls pairs in dataset order. Each worker runs the whole attempt loop of
a pair (attempt, backoff, attempt), so a backoff keeps its concurrency slot: an overloaded target
does not get more load exactly when it asks to wait. Cancelling `run_cases` cancels the attempts
in flight; the adapters release their processes and connections while unwinding.
"""

import asyncio
import os
import random
import warnings
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from magistrate.datasets import Suite
from magistrate.metrics.registry import JUDGE_KIND, MetricRegistry
from magistrate.metrics.resolve import MetricConfigError, ResolvedMetric, resolve_metrics
from magistrate.metrics.scoring import close_scorers, score_results
from magistrate.runner.artifact import build_artifact, case_result, config_hash
from magistrate.runner.baseline import Baseline
from magistrate.runner.budget import Budget, BudgetExceeded
from magistrate.runner.cache import CacheEntry, CacheSettings, ResponseCache
from magistrate.runner.clock import Clock, SystemClock
from magistrate.runner.env import resolve_target
from magistrate.runner.journal import (
    JournalHeader,
    JournalState,
    JournalWriter,
    journal_path,
)
from magistrate.runner.ratelimit import TokenBucket
from magistrate.runner.retry import RetryPolicy
from magistrate.runner.targets import Target, create_target
from magistrate.runner.trace import RunTrace
from magistrate.runner.ulid import new_ulid
from magistrate.traces import build_trace_resolvers
from magistrate_contracts import (
    Case,
    CaseRequest,
    Executed,
    ExecutionMode,
    InfraErrorKind,
    InfraFailure,
    JudgeMode,
    MetricConfig,
    ProtocolViolation,
    RequestCase,
    RunArtifact,
    RunConfig,
    SuiteConfig,
    TargetResult,
    TraceRef,
)

__all__ = [
    "BudgetExceeded",
    "PairResult",
    "ResultCallback",
    "effective_mode",
    "run_cases",
    "run_suite",
    "with_judge_mode",
]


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
    baseline_trace_ref: TraceRef | None = None
    cached: bool = False
    """True when the outcome came from the response cache: the target was not called."""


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
    trace: RunTrace,
    on_failure: ResultCallback | None,
    cache: CacheSettings | None = None,
) -> PairResult:
    key = cache.key(request) if cache is not None else None
    if cache is not None and key is not None:
        entry = _cache_get(cache, key)
        if entry is not None:  # no rate limit, no retry: the target is not called
            return PairResult(
                case_id=request.case.id,
                repetition=request.repetition,
                result=Executed(entry.outcome),
                kind=None,
                attempts=0,
                latency_s=entry.latency_ms / 1000,
                baseline_trace_ref=request.baseline_trace_ref,
                cached=True,
            )
    pair = await _attempts(
        request,
        target=target,
        timeout_s=timeout_s,
        policy=policy,
        bucket=bucket,
        clock=clock,
        rng=rng,
        trace=trace,
        on_failure=on_failure,
    )
    # An outcome is the answer of the agent, error or not; an infrastructure failure never is.
    if cache is not None and key is not None and isinstance(pair.result, Executed):
        _cache_put(cache, key, CacheEntry(pair.result.outcome, pair.latency_s * 1000))
    return pair


def _cache_warning(cache: CacheSettings, action: str, exc: OSError) -> None:
    """The cache is an optimisation: a disk failure is one warning per run, never an abort."""
    if cache.warned:
        return
    cache.warned.append(True)
    warnings.warn(
        f"the response cache cannot be {action} ({type(exc).__name__}: {exc}); "
        "the run continues without it",
        RuntimeWarning,
        stacklevel=3,
    )


def _cache_get(cache: CacheSettings, key: str) -> CacheEntry | None:
    try:
        return cache.cache.get(key)
    except OSError as exc:
        _cache_warning(cache, "read", exc)
        return None


def _cache_put(cache: CacheSettings, key: str, entry: CacheEntry) -> None:
    try:
        cache.cache.put(key, entry)
    except OSError as exc:
        _cache_warning(cache, "written", exc)


async def _attempts(
    request: CaseRequest,
    *,
    target: Target,
    timeout_s: float,
    policy: RetryPolicy,
    bucket: TokenBucket | None,
    clock: Clock,
    rng: random.Random,
    trace: RunTrace,
    on_failure: ResultCallback | None,
) -> PairResult:
    attempt = 0
    while True:
        attempt += 1
        if bucket is not None:
            await bucket.acquire()
        # Every attempt is a call of its own: a new span under the run's trace (RUN-05).
        request = request.model_copy(update={"trace_context": trace.new_context()})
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
            baseline_trace_ref=request.baseline_trace_ref,
        )
        if pair.kind is not None and on_failure is not None:
            on_failure(pair)
        if not policy.should_retry(result, attempt):
            return pair
        await clock.sleep(policy.delay(attempt, rng))


def _requests(
    cases: Iterable[Case],
    *,
    run_id: str,
    mode: ExecutionMode,
    repetitions: int,
    baseline: Baseline | None = None,
    skip: Collection[tuple[str, int]] = (),
) -> Iterator[CaseRequest]:
    # Only a `hybrid` run reuses the baseline (RUN-11); in any other mode it is not sent.
    use = baseline if mode is ExecutionMode.HYBRID else None
    for case in cases:
        request_case = RequestCase.model_validate(case.model_dump())
        for repetition in range(repetitions):
            if (case.id, repetition) in skip:
                continue
            yield CaseRequest(
                run_id=run_id,
                case=request_case,
                mode=mode,
                repetition=repetition,
                baseline_trace_ref=use.trace_for(case.id, repetition) if use else None,
            )


async def run_cases(
    cases: Sequence[Case],
    *,
    target: Target,
    run_config: RunConfig,
    run_id: str,
    mode: ExecutionMode,
    clock: Clock,
    rng: random.Random,
    trace: RunTrace | None = None,
    baseline: Baseline | None = None,
    on_result: ResultCallback | None = None,
    on_failure: ResultCallback | None = None,
    cache: CacheSettings | None = None,
    skip: Collection[tuple[str, int]] = (),
    budget: Budget | None = None,
) -> list[PairResult]:
    """Run every pair through a prepared `target`; one result per pair, in completion order.

    `skip` holds the (case id, repetition) pairs that already have a result (a resumed run);
    `cache` answers a pair without calling the target (RUN-09). Every executed pair is counted
    in `budget`; when it passes the limit no new pair starts, the pairs in flight are cancelled
    and `BudgetExceeded` is raised (the pair that passed it was already given to `on_result`).

    Every attempt carries a new span of `trace` (a new trace when omitted). `on_failure` is
    called for every failed attempt (`attempts` is its number), `on_result` once per pair with
    its final result. With `baseline` and `mode` `hybrid`, each request carries the baseline
    trace of its case (RUN-11).
    """
    run_trace = trace if trace is not None else RunTrace.start({})
    pending = _requests(
        cases,
        run_id=run_id,
        mode=mode,
        repetitions=run_config.repetitions,
        baseline=baseline,
        skip=skip,
    )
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
                trace=run_trace,
                on_failure=on_failure,
                cache=cache,
            )
            results.append(result)
            if on_result is not None:
                on_result(result)
            if budget is not None and not result.cached:
                outcome = result.result.outcome if isinstance(result.result, Executed) else None
                budget.add(outcome.usage.cost_usd if outcome is not None else None)

    workers = min(run_config.concurrency, len(cases) * run_config.repetitions - len(skip))
    try:
        async with asyncio.TaskGroup() as group:
            for _ in range(max(workers, 0)):
                group.create_task(worker())
    except ExceptionGroup as group_error:
        exceeded = group_error.subgroup(BudgetExceeded)
        if exceeded is not None:
            raise exceeded.exceptions[0] from None
        raise
    return results


TargetFactory = Callable[[Suite, Mapping[str, str]], Target]


def _default_target(suite: Suite, environ: Mapping[str, str]) -> Target:
    resolved = resolve_target(suite.config.target, environ)
    return create_target(
        resolved, suite.root, concurrency=suite.config.run.concurrency, environ=environ
    )


def with_judge_mode(config: SuiteConfig, mode: JudgeMode | None) -> SuiteConfig:
    """`config` with `judge.mode` set to `mode` in every `builtin.judge` metric.

    A `judge` that is not an object is left alone: its validation reports it.
    """
    if mode is None:
        return config
    metrics = []
    for metric in config.metrics:
        judge = (metric.model_extra or {}).get("judge")
        if metric.kind == JUDGE_KIND and isinstance(judge, dict):
            data = metric.model_dump() | {"judge": judge | {"mode": mode}}
            metric = MetricConfig.model_validate(data)
        metrics.append(metric)
    return config.model_copy(update={"metrics": metrics})


def effective_mode(
    config: SuiteConfig, requested: ExecutionMode | None, *, has_baseline: bool = False
) -> ExecutionMode:
    """The mode of the run (RUN-06, ADR-0011 D2).

    The requested mode is `requested`, else `hybrid` with a baseline, else `target.mode`.
    `hybrid` without a baseline is `live` (nothing to reuse); a supported mode is itself; an
    unsupported one is `target.mode` when only the baseline asked for it (so base and head run
    in the same mode), else `live`.
    """
    asked = requested
    if asked is None:
        asked = ExecutionMode.HYBRID if has_baseline else config.target.mode
    if asked is ExecutionMode.HYBRID and not has_baseline:
        return ExecutionMode.LIVE
    if config.target.supports(asked):
        return asked
    if requested is None and has_baseline:
        return config.target.mode
    return ExecutionMode.LIVE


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
    judge_mode: JudgeMode | None = None,
    mode: ExecutionMode | None = None,
    baseline: Baseline | None = None,
    target_version: str | None = None,
    cache: ResponseCache | None = None,
    budget: Budget | None = None,
    resume: JournalState | None = None,
    runs_dir: Path | None = None,
) -> RunArtifact:
    """Resolve the metrics, prepare the target, run every pair, score and build the artifact.

    `judge_mode` overrides the mode of every `builtin.judge` metric; the `config_hash` stays the
    one of the config as written (llm-judge D14). `mode` asks for an execution mode instead of
    `target.mode`; the run uses `effective_mode` and records it in the artifact. `baseline`
    supplies the traces a `hybrid` run reuses (RUN-11), recorded only in that mode.

    `target_version` is recorded in the artifact (never in the `config_hash`) and keys `cache`
    (RUN-09), which needs it. `budget` counts the cost of the executed pairs and stops the run
    with `BudgetExceeded` (NFR-03). With `runs_dir`, every finished pair goes to
    `<runs_dir>/<run_id>/journal.jsonl` (RUN-10), which `run_suite` leaves on disk: the caller
    removes it once the `run.json` is written. `resume` is a journal read by `read_journal`: the
    run keeps its `run_id` and `created_at` and only executes the pairs it lacks; a journal of
    another run raises `JournalError` before the target is created.

    Raises `BaselineError` when a baseline the run uses (`hybrid`) is of another suite,
    `MetricConfigError` before the target is even created, and `InterpolationError` or
    `TargetSetupError` before the first case. When cancelled, nothing is returned and the
    target is closed.
    """
    if cache is not None and target_version is None:
        msg = "the response cache needs a target_version"
        raise ValueError(msg)
    effective = effective_mode(suite.config, mode, has_baseline=baseline is not None)
    if effective is not ExecutionMode.HYBRID:
        baseline = None  # ignored outside hybrid (ADR-0011 D2): never checked nor recorded
    if baseline is not None:
        baseline.check_suite(suite.config.suite)
    environ = dict(os.environ) if environ is None else environ
    resolvers, resolver_issues = build_trace_resolvers(
        suite.config, config_path=suite.config_path, root=suite.root, environ=environ
    )
    try:
        metrics = resolve_metrics(
            with_judge_mode(suite.config, judge_mode),
            config_path=suite.config_path,
            root=suite.root,
            registry=registry,
            environ=environ,
            trace_resolvers=resolvers,
            extra_issues=resolver_issues,
        )
    except MetricConfigError as exc:
        await close_scorers(exc.built)
        if resolvers is not None:
            await resolvers.aclose()
        raise
    try:
        return await _run_and_score(
            suite,
            metrics,
            environ=environ,
            clock=clock or SystemClock(),
            rng=rng or random.Random(),  # noqa: S311 - jitter and ULID randomness, not secrets
            target_factory=target_factory,
            mode=effective,
            baseline=baseline,
            on_start=on_start,
            on_result=on_result,
            on_failure=on_failure,
            target_version=target_version,
            cache=CacheSettings.for_suite(cache, suite, target_version)
            if cache is not None and target_version is not None
            else None,
            budget=budget,
            resume=resume,
            runs_dir=runs_dir,
        )
    finally:
        await close_scorers(metrics)
        if resolvers is not None:
            await resolvers.aclose()


async def _run_and_score(
    suite: Suite,
    metrics: tuple[ResolvedMetric, ...],
    *,
    environ: Mapping[str, str],
    clock: Clock,
    rng: random.Random,
    target_factory: TargetFactory,
    mode: ExecutionMode,
    baseline: Baseline | None,
    on_start: Callable[[str, datetime], None] | None,
    on_result: ResultCallback | None,
    on_failure: ResultCallback | None,
    target_version: str | None,
    cache: CacheSettings | None,
    budget: Budget | None,
    resume: JournalState | None,
    runs_dir: Path | None,
) -> RunArtifact:
    baseline_run_id = baseline.run_id if baseline is not None else None

    def header_of(run_id: str, created_at: datetime) -> JournalHeader:
        return JournalHeader(
            run_id=run_id,
            created_at=created_at,
            suite=suite.config.suite,
            config_hash=config_hash(suite.config),
            dataset_hash=suite.dataset.hash,
            mode=mode.value,
            baseline_run_id=baseline_run_id,
            target_version=target_version,
        )

    if resume is not None:
        resume.check(header_of(resume.header.run_id, resume.header.created_at))
    previous = resume.results if resume is not None else []
    target = target_factory(suite, environ)
    journal: JournalWriter | None = None
    try:
        await target.prepare()
        if resume is not None:
            created_at, run_id = resume.header.created_at, resume.header.run_id
        else:
            created_at = clock.now_utc()
            run_id = new_ulid(created_at, rng)
        started = clock.monotonic()
        if runs_dir is not None:
            path = resume.path if resume is not None else journal_path(runs_dir, run_id)
            journal = (
                JournalWriter(path, resume.header, resume_size=resume.size)
                if resume is not None
                else JournalWriter(path, header_of(run_id, created_at))
            )
        if on_start is not None:
            on_start(run_id, created_at)

        def record(pair: PairResult) -> None:
            if journal is not None:  # first on disk, then reported: the journal never lags
                journal.add_result(case_result(pair))
            if on_result is not None:
                on_result(pair)

        try:
            results = await run_cases(
                suite.dataset.cases,
                target=target,
                run_config=suite.config.run,
                run_id=run_id,
                mode=mode,
                clock=clock,
                rng=rng,
                trace=RunTrace.start(environ),
                baseline=baseline,
                on_result=record,
                on_failure=on_failure,
                cache=cache,
                skip={(result.case_id, result.repetition) for result in previous},
                budget=budget,
            )
        finally:
            segment_s = clock.monotonic() - started
            if journal is not None:
                journal.add_segment(segment_s)
        duration_s = (resume.duration_s if resume is not None else 0.0) + segment_s
    finally:
        if journal is not None:
            journal.close()
        await target.aclose()
    # Scored only after every pair ran: the same function rescoring a stored run uses.
    scored = await score_results(
        [*previous, *(case_result(pair) for pair in results)],
        {case.id: case for case in suite.dataset.cases},
        metrics,
        concurrency=suite.config.run.concurrency,
    )
    return build_artifact(
        run_id=run_id,
        created_at=created_at,
        config=suite.config,
        mode=mode,
        dataset_hash=suite.dataset.hash,
        results=scored,
        metrics={metric.name: metric.definition for metric in metrics},
        duration_s=duration_s,
        baseline_run_id=baseline_run_id if mode is ExecutionMode.HYBRID else None,
        target_version=target_version,
    )
