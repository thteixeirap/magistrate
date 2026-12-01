"""The baseline of a `hybrid` run: traces by case, mode resolution, record in the artifact."""

import asyncio
import random

import pytest

from magistrate.runner.baseline import Baseline, BaselineError
from magistrate.runner.execute import effective_mode, run_suite
from magistrate_contracts import (
    CaseOutcome,
    CaseRequest,
    Executed,
    ExecutionMode,
    InfraFailure,
    RunArtifact,
    TargetResult,
    TraceRef,
)
from tests.runner.helpers import FakeClock, FakeTarget, echo, fake_factory, make_cases, make_suite

HYBRID_TARGET: dict[str, object] = {"kind": "shell", "command": ["agent"], "modes": ["hybrid"]}


def traced(request: CaseRequest, attempt: int) -> TargetResult:
    ref = TraceRef(system="chronicle", id=f"{request.case.id}-{request.repetition}")
    return Executed(CaseOutcome(case_id=request.case.id, output={}, trace_ref=ref))


def go(
    target: FakeTarget,
    *,
    cases: int = 2,
    repetitions: int = 1,
    baseline: Baseline | None = None,
    mode: ExecutionMode | None = None,
    suite_target: dict[str, object] | None = None,
) -> RunArtifact:
    suite = make_suite(
        make_cases(cases), target=suite_target or HYBRID_TARGET, run={"repetitions": repetitions}
    )
    return asyncio.run(
        run_suite(
            suite,
            environ={},
            clock=FakeClock(),
            rng=random.Random(0),
            target_factory=fake_factory(target),
            mode=mode,
            baseline=baseline,
        )
    )


def base_run(**kwargs: object) -> RunArtifact:
    return go(FakeTarget(traced), **kwargs)  # type: ignore[arg-type]


def ref(case: str, repetition: int) -> TraceRef:
    return TraceRef(system="chronicle", id=f"{case}-{repetition}")


def test_trace_of_the_same_repetition() -> None:
    baseline = Baseline.from_run(base_run(repetitions=2))
    target = FakeTarget()

    go(target, repetitions=2, baseline=baseline)

    sent = {(r.case.id, r.repetition): r.baseline_trace_ref for r in target.requests}
    assert sent[("c0", 1)] == ref("c0", 1)
    assert sent[("c1", 0)] == ref("c1", 0)


def test_baseline_with_fewer_repetitions_falls_back_to_the_lowest() -> None:
    baseline = Baseline.from_run(base_run(repetitions=1))
    target = FakeTarget()

    go(target, repetitions=3, baseline=baseline)

    assert {r.baseline_trace_ref for r in target.requests if r.case.id == "c0"} == {ref("c0", 0)}
    assert len(target.requests) == 6


def test_case_without_trace_goes_without_baseline_trace_ref() -> None:
    def script(request: CaseRequest, attempt: int) -> TargetResult:
        if request.case.id == "c1":
            return InfraFailure("boom", exit_code=1)
        return traced(request, attempt)

    baseline = Baseline.from_run(go(FakeTarget(script), cases=3))
    target = FakeTarget()

    artifact = go(target, cases=4, baseline=baseline)

    sent = {r.case.id: r.baseline_trace_ref for r in target.requests}
    assert sent["c0"] is not None
    assert sent["c1"] is None
    assert sent["c3"] is None
    assert artifact.baseline_run_id == baseline.run_id
    recorded = {c.case_id: c.baseline_trace_ref for c in artifact.cases}
    assert recorded == sent


def test_baseline_of_another_suite_is_an_error() -> None:
    baseline = Baseline.from_run(base_run()).__class__(run_id="x", suite="other", traces={})
    target = FakeTarget()

    with pytest.raises(BaselineError, match=r"'other'.*'demo'"):
        go(target, baseline=baseline)

    assert target.requests == []


def test_hybrid_run_records_the_baseline() -> None:
    base = base_run()
    artifact = go(FakeTarget(), baseline=Baseline.from_run(base))

    assert artifact.mode is ExecutionMode.HYBRID
    assert artifact.baseline_run_id == base.run_id
    assert all(c.baseline_trace_ref is not None for c in artifact.cases)


def test_ignored_baseline_is_not_recorded() -> None:
    baseline = Baseline.from_run(base_run())
    target = FakeTarget()

    artifact = go(
        target,
        baseline=baseline,
        suite_target={"kind": "shell", "command": ["agent"], "mode": "replay"},
    )

    assert artifact.mode is ExecutionMode.REPLAY
    assert artifact.baseline_run_id is None
    assert all(c.baseline_trace_ref is None for c in artifact.cases)
    assert all(r.baseline_trace_ref is None for r in target.requests)


def test_baseline_is_not_part_of_the_config_hash() -> None:
    baseline = Baseline.from_run(base_run())

    with_baseline = go(FakeTarget(echo), baseline=baseline)
    without = go(FakeTarget(echo))

    assert with_baseline.config_hash == without.config_hash


@pytest.mark.parametrize(
    ("target", "requested", "has_baseline", "expected"),
    [
        ({"modes": ["hybrid"]}, None, True, ExecutionMode.HYBRID),
        ({"mode": "replay"}, None, True, ExecutionMode.REPLAY),
        ({"mode": "hybrid"}, None, False, ExecutionMode.LIVE),
        ({"modes": ["hybrid"]}, ExecutionMode.HYBRID, False, ExecutionMode.LIVE),
        ({}, ExecutionMode.HYBRID, True, ExecutionMode.LIVE),
        ({"modes": ["hybrid"]}, ExecutionMode.LIVE, True, ExecutionMode.LIVE),
        ({"mode": "fake"}, None, False, ExecutionMode.FAKE),
    ],
)
def test_effective_mode_with_baseline(
    target: dict[str, object],
    requested: ExecutionMode | None,
    has_baseline: bool,
    expected: ExecutionMode,
) -> None:
    config = make_suite(
        make_cases(1), target={"kind": "shell", "command": ["agent"], **target}
    ).config

    assert effective_mode(config, requested, has_baseline=has_baseline) is expected


def test_baseline_of_another_suite_is_ignored_when_the_run_is_not_hybrid() -> None:
    """Review: an ignored baseline must not fail the run (a PR renaming `suite:`)."""
    baseline = Baseline(run_id="x", suite="other", traces={})
    target = FakeTarget()

    artifact = go(
        target,
        baseline=baseline,
        suite_target={"kind": "shell", "command": ["agent"], "mode": "replay"},
    )

    assert artifact.mode is ExecutionMode.REPLAY
    assert artifact.baseline_run_id is None
    assert len(target.requests) == 2


def test_fallback_trace_is_the_lowest_repetition_whatever_the_order() -> None:
    baseline = Baseline(
        run_id="x", suite="demo", traces={("a", 3): ref("a", 3), ("a", 1): ref("a", 1)}
    )

    assert baseline.trace_for("a", 0) == ref("a", 1)
    assert baseline.trace_for("a", 3) == ref("a", 3)
    assert baseline.trace_for("b", 0) is None
