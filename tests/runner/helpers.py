"""Shared helpers for the runner tests."""

import asyncio
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path

from magistrate.datasets import Dataset, Suite
from magistrate.runner.env import resolve_target
from magistrate.runner.targets import TargetResponse
from magistrate_contracts import (
    Case,
    CaseOutcome,
    CaseRequest,
    Executed,
    SuiteConfig,
    TargetResult,
    Usage,
)


class FakeClock:
    """A clock whose `sleep` only moves time forward, and records each wait.

    Sleeps add up even when tasks sleep concurrently, so tests that need parallel waits
    measure them through `sleeps`, not through `monotonic()`.
    """

    def __init__(self, start: datetime | None = None) -> None:
        self.start = start or datetime(2026, 11, 25, 12, 0, tzinfo=UTC)
        self.now = 0.0
        self.sleeps: list[float] = []

    def monotonic(self) -> float:
        return self.now

    def now_utc(self) -> datetime:
        return self.start + timedelta(seconds=self.now)

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds
        await asyncio.sleep(0)


# ------------------------------------------------------------------ fake target and suites

Script = Callable[[CaseRequest, int], TargetResult]
"""Result for a request, given the 1-based attempt number of its (case, repetition) pair."""


def echo(request: CaseRequest, attempt: int) -> TargetResult:
    return Executed(CaseOutcome(case_id=request.case.id, output=request.case.input))


class FakeTarget:
    """A scripted target in memory that records requests and the concurrency it saw."""

    def __init__(self, script: Script = echo, *, delay_s: float = 0.0) -> None:
        self.script = script
        self.delay_s = delay_s
        self.requests: list[CaseRequest] = []
        self.attempts: Counter[tuple[str, int]] = Counter()
        self.in_flight = 0
        self.peak = 0
        self.prepared = False
        self.closed = False

    async def prepare(self) -> None:
        self.prepared = True

    async def attempt(self, request: CaseRequest) -> TargetResponse:
        key = (request.case.id, request.repetition)
        self.attempts[key] += 1
        self.requests.append(request)
        self.in_flight += 1
        self.peak = max(self.peak, self.in_flight)
        try:
            if self.delay_s:
                await asyncio.sleep(self.delay_s)
            return TargetResponse(self.script(request, self.attempts[key]))
        finally:
            self.in_flight -= 1

    async def aclose(self) -> None:
        self.closed = True


def make_cases(count: int, **fields: object) -> list[Case]:
    return [Case.model_validate({"id": f"c{i}", "input": {"n": i}, **fields}) for i in range(count)]


def make_suite(
    cases: Sequence[Case],
    *,
    root: Path | None = None,
    target: dict[str, object] | None = None,
    run: dict[str, object] | None = None,
    metrics: list[dict[str, object]] | None = None,
    trace_resolvers: dict[str, object] | None = None,
) -> Suite:
    root = root or Path("/nonexistent-suite")
    config = SuiteConfig.model_validate(
        {
            "suite": "demo",
            "target": target or {"kind": "shell", "command": ["agent"]},
            "dataset": {"path": "cases.jsonl"},
            "run": run or {},
            "metrics": metrics or [{"name": "exact", "kind": "builtin.exact_match"}],
            **({"trace_resolvers": trace_resolvers} if trace_resolvers else {}),
        }
    )
    dataset = Dataset(
        path=root / "cases.jsonl",
        cases=tuple(cases),
        refs=(),
        hash=DATASET_HASH,
        total_cases=len(cases),
    )
    return Suite(config_path=root / "magistrate.yaml", root=root, config=config, dataset=dataset)


DATASET_HASH = "sha256:" + "0" * 64


def fake_factory(target: FakeTarget) -> Callable[[Suite, Mapping[str, str]], FakeTarget]:
    def factory(suite: Suite, environ: Mapping[str, str]) -> FakeTarget:
        resolve_target(suite.config.target, environ)  # interpolation errors still surface
        return target

    return factory


def costing(cost_usd: float | None) -> Script:
    """A script whose outcomes report `cost_usd`."""

    def script(request: CaseRequest, attempt: int) -> TargetResult:
        usage = Usage(cost_usd=cost_usd)
        return Executed(
            CaseOutcome(case_id=request.case.id, output=request.case.input, usage=usage)
        )

    return script
