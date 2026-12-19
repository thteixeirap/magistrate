"""`run_suite` end to end on a fake target, and the `RunArtifact` it builds (design D10)."""

import asyncio
import hashlib
import random
from collections.abc import Mapping
from pathlib import Path

import pytest

from magistrate.datasets import Suite
from magistrate.datasets.hashing import canonical_json
from magistrate.metrics.resolve import MetricConfigError
from magistrate.runner.artifact import config_hash
from magistrate.runner.env import InterpolationError
from magistrate.runner.execute import effective_mode, run_suite
from magistrate.runner.targets import TargetResponse, TargetSetupError
from magistrate_contracts import (
    Aggregate,
    CaseError,
    CaseOutcome,
    CaseRequest,
    Executed,
    ExecutionMode,
    InfraFailure,
    MetricDefinition,
    RunArtifact,
    TargetResult,
    Usage,
)
from tests.runner.helpers import (
    DATASET_HASH,
    FakeClock,
    FakeTarget,
    echo,
    fake_factory,
    make_cases,
    make_suite,
)


def execute(
    suite: Suite,
    target: FakeTarget,
    *,
    environ: Mapping[str, str] | None = None,
    seed: int = 0,
) -> RunArtifact:
    return asyncio.run(
        run_suite(
            suite,
            environ=environ or {},
            clock=FakeClock(),
            rng=random.Random(seed),
            target_factory=fake_factory(target),
        )
    )


def test_artifact_is_valid_and_describes_the_run() -> None:
    target = FakeTarget()
    suite = make_suite(
        make_cases(3),
        run={"repetitions": 2},
        target={"kind": "shell", "command": ["agent"], "mode": "replay"},
    )

    artifact = execute(suite, target)

    assert RunArtifact.model_validate_json(artifact.model_dump_json()) == artifact
    assert artifact.suite == "demo"
    assert artifact.mode == "replay"
    assert artifact.dataset_hash == DATASET_HASH
    assert artifact.config_hash == config_hash(suite.config)
    assert artifact.created_at == FakeClock().start
    assert len(artifact.cases) == 6
    assert all(case.scores == {"exact": None} for case in artifact.cases)  # no `expected`
    assert artifact.aggregates == {"exact": Aggregate(n=0, mean=None)}
    assert artifact.metrics == {
        "exact": MetricDefinition(
            kind="builtin.exact_match", type="binary", direction="higher_is_better"
        )
    }
    assert {request.run_id for request in target.requests} == {artifact.run_id}
    assert target.prepared
    assert target.closed


def test_order_is_stable_whatever_the_completion_order() -> None:
    cases = make_cases(12)

    def shuffled(seed: int) -> list[tuple[str, int]]:
        delays = random.Random(seed)

        class Jittery(FakeTarget):
            async def attempt(self, request: CaseRequest) -> TargetResponse:
                await asyncio.sleep(delays.random() / 1000)
                return await super().attempt(request)

        artifact = execute(make_suite(cases, run={"repetitions": 2, "concurrency": 6}), Jittery())
        return [(case.case_id, case.repetition) for case in artifact.cases]

    first, second = shuffled(1), shuffled(2)

    assert first == second == sorted(first)
    assert first[:3] == [("c0", 0), ("c0", 1), ("c1", 0)]
    assert ("c10", 0) < ("c2", 0)  # code point order, not numeric
    assert first.index(("c10", 0)) < first.index(("c2", 0))


def test_totals() -> None:
    def script(request: CaseRequest, attempt: int) -> TargetResult:
        match request.case.id:
            case "c0":
                return InfraFailure("target exited with code 1", exit_code=1)
            case "c1":
                error = CaseError(type="max_iterations", message="gave up")
                return Executed(CaseOutcome(case_id="c1", error=error, usage=Usage(cost_usd=0.10)))
            case "c2":
                return Executed(CaseOutcome(case_id="c2", usage=Usage(cost_usd=0.20)))
            case _:
                return echo(request, attempt)

    artifact = execute(make_suite(make_cases(4), run={"retries": 0}), FakeTarget(script))

    assert artifact.totals.error_rate == 0.25  # only the infrastructure error
    assert artifact.totals.cost_usd == pytest.approx(0.30)
    assert artifact.totals.duration_s >= 0


def test_infra_error_is_recorded_without_an_outcome() -> None:
    def script(request: CaseRequest, attempt: int) -> TargetResult:
        return InfraFailure("target exited with code 137")

    artifact = execute(make_suite(make_cases(1), run={"retries": 2}), FakeTarget(script))

    [case] = artifact.cases
    assert case.outcome is None
    assert case.infra_error is not None
    assert case.infra_error.detail == "target exited with code 137"
    assert case.infra_error.attempts == 3
    assert case.infra_error.kind == "infra_failure"
    assert artifact.totals.error_rate == 1


def test_reported_usage_is_kept_as_reported() -> None:
    def script(request: CaseRequest, attempt: int) -> TargetResult:
        usage = Usage(input_tokens=18234, cache_read_tokens=15000, cost_usd=0.142)
        return Executed(
            CaseOutcome(case_id=request.case.id, usage=usage, measurements={"iterations": 3})
        )

    artifact = execute(make_suite(make_cases(1)), FakeTarget(script))

    [case] = artifact.cases
    assert case.outcome is not None
    assert case.outcome.usage.input_tokens == 18234
    assert case.outcome.usage.cache_read_tokens == 15000
    assert case.outcome.usage.cost_usd == 0.142
    assert case.outcome.usage.output_tokens is None
    assert case.outcome.measurements == {"iterations": 3}
    assert "output_tokens" not in case.outcome.usage.model_dump(exclude_none=True)


def test_config_hash_does_not_depend_on_secrets() -> None:
    suite = make_suite(
        make_cases(1),
        target={
            "kind": "http",
            "url": "http://agent.test",
            "headers": {"Authorization": "Bearer ${AGENT_TOKEN}"},
        },
    )

    first = execute(suite, FakeTarget(), environ={"AGENT_TOKEN": "first-s3cr3t"})
    second = execute(suite, FakeTarget(), environ={"AGENT_TOKEN": "second-s3cr3t"})

    assert first.config_hash == second.config_hash
    for artifact in (first, second):
        assert "s3cr3t" not in artifact.model_dump_json()


def test_config_hash_changes_with_the_config() -> None:
    one = make_suite(make_cases(1), run={"concurrency": 2})
    other = make_suite(make_cases(1), run={"concurrency": 3})

    assert config_hash(one.config) != config_hash(other.config)
    assert config_hash(one.config).startswith("sha256:")


def test_missing_variable_fails_before_the_first_case() -> None:
    suite = make_suite(
        make_cases(2), target={"kind": "shell", "command": ["agent"], "env": {"KEY": "${NOPE}"}}
    )
    target = FakeTarget()

    with pytest.raises(InterpolationError, match=r"target\.env\.KEY: environment variable NOPE"):
        execute(suite, target)

    assert target.requests == []


def test_setup_error_fails_before_the_first_case(tmp_path: Path) -> None:
    suite = make_suite(
        make_cases(2), root=tmp_path, target={"kind": "shell", "command": ["nao-existe-agent"]}
    )

    with pytest.raises(TargetSetupError, match="nao-existe-agent"):
        asyncio.run(run_suite(suite, environ={"PATH": ""}))


def test_run_ids_differ_between_runs() -> None:
    suite = make_suite(make_cases(1))

    first = execute(suite, FakeTarget(), seed=1)
    second = execute(suite, FakeTarget(), seed=2)

    assert first.run_id != second.run_id


def test_scores_in_the_artifact() -> None:
    def script(request: CaseRequest, attempt: int) -> TargetResult:
        tool = "create_refund" if request.case.id != "c2" else "cancel_order"
        usage = Usage(cost_usd=0.01) if request.case.id != "c1" else Usage()
        return Executed(CaseOutcome(case_id=request.case.id, output={"tool": tool}, usage=usage))

    suite = make_suite(
        make_cases(3, expected={"tool": "create_refund"}),
        metrics=[
            {
                "name": "tool_correct",
                "kind": "builtin.exact_match",
                "output_path": "tool",
                "expected_path": "tool",
                "critical": True,
            },
            {"name": "cost", "kind": "builtin.cost"},
        ],
    )

    artifact = execute(suite, FakeTarget(script))

    assert [case.scores for case in artifact.cases] == [
        {"tool_correct": 1.0, "cost": 0.01},
        {"tool_correct": 1.0, "cost": None},
        {"tool_correct": 0.0, "cost": 0.01},
    ]
    assert artifact.aggregates["tool_correct"].n == 3
    assert artifact.aggregates["tool_correct"].mean == pytest.approx(2 / 3)
    assert artifact.aggregates["cost"].n == 2
    assert artifact.aggregates["cost"].mean == pytest.approx(0.01)
    # Constant values: the interval is a point; binary 0/1 cases get Wilson (STA-01).
    cost_ci = artifact.aggregates["cost"].ci
    assert cost_ci is not None
    assert cost_ci.low == cost_ci.high == pytest.approx(0.01)
    tool_ci = artifact.aggregates["tool_correct"].ci
    assert tool_ci is not None
    assert tool_ci.level == 0.95
    assert tool_ci.low < 2 / 3 < tool_ci.high
    assert set(artifact.metrics) == {"tool_correct", "cost"}
    assert artifact.metrics["tool_correct"].critical is True
    assert artifact.metrics["cost"].direction == "lower_is_better"


def test_infra_errors_have_null_scores() -> None:
    def script(request: CaseRequest, attempt: int) -> TargetResult:
        return InfraFailure("target exited with code 1", exit_code=1)

    suite = make_suite(
        make_cases(2), run={"retries": 0}, metrics=[{"name": "ok", "kind": "builtin.no_error"}]
    )

    artifact = execute(suite, FakeTarget(script))

    assert [case.scores for case in artifact.cases] == [{"ok": None}, {"ok": None}]
    assert artifact.aggregates == {"ok": Aggregate(n=0, mean=None)}


def test_invalid_metric_fails_before_the_target_is_created() -> None:
    created: list[Suite] = []

    def factory(suite: Suite, environ: Mapping[str, str]) -> FakeTarget:
        created.append(suite)
        return FakeTarget()

    suite = make_suite(make_cases(2), metrics=[{"name": "x", "kind": "builtin.exact_macth"}])

    with pytest.raises(MetricConfigError, match=r"builtin\.exact_macth"):
        asyncio.run(run_suite(suite, environ={}, clock=FakeClock(), target_factory=factory))

    assert created == []


@pytest.mark.parametrize(
    ("target", "requested", "expected"),
    [
        ({"modes": ["replay", "hybrid"]}, ExecutionMode.REPLAY, ExecutionMode.REPLAY),
        ({"modes": ["replay", "hybrid"]}, ExecutionMode.HYBRID, ExecutionMode.LIVE),
        ({"mode": "replay"}, ExecutionMode.FAKE, ExecutionMode.LIVE),
        ({"mode": "fake"}, None, ExecutionMode.FAKE),
        ({"mode": "replay"}, ExecutionMode.LIVE, ExecutionMode.LIVE),
        ({}, ExecutionMode.HYBRID, ExecutionMode.LIVE),
    ],
)
def test_effective_mode_goes_to_every_request_and_to_the_artifact(
    target: dict[str, object], requested: ExecutionMode | None, expected: ExecutionMode
) -> None:
    fake = FakeTarget()
    suite = make_suite(make_cases(2), target={"kind": "shell", "command": ["agent"], **target})

    artifact = asyncio.run(
        run_suite(
            suite,
            environ={},
            clock=FakeClock(),
            rng=random.Random(0),
            target_factory=fake_factory(fake),
            mode=requested,
        )
    )

    assert effective_mode(suite.config, requested) is expected
    assert {request.mode for request in fake.requests} == {expected}
    assert artifact.mode == expected
    assert artifact.config_hash == config_hash(suite.config)


def test_config_hash_without_modes_is_the_one_before_contracts_0_6_0() -> None:
    config = make_suite(make_cases(1)).config
    legacy = config.model_dump(mode="json")
    del legacy["target"]["modes"]  # the field did not exist before 0.6.0
    del legacy["trace_resolvers"]  # nor this one before 0.10.0

    expected = "sha256:" + hashlib.sha256(canonical_json(legacy)).hexdigest()
    assert config_hash(config) == expected


def test_config_hash_ignores_the_order_of_modes() -> None:
    def hashed(modes: list[str]) -> str:
        target: dict[str, object] = {"kind": "shell", "command": ["agent"], "modes": modes}
        return config_hash(make_suite(make_cases(1), target=target).config)

    assert hashed(["replay", "live"]) == hashed(["live", "replay"])
    assert hashed(["replay"]) != hashed([])


# ----------------------------------------------------------- derived_from and totals (RSC-02)


def test_derived_from_and_totals_are_optional_and_recorded() -> None:
    suite = make_suite(make_cases(2))
    plain_run = execute(suite, FakeTarget())
    assert plain_run.derived_from is None

    from magistrate.runner.artifact import build_artifact
    from magistrate_contracts import Totals

    totals = Totals(cost_usd=9.0, duration_s=42.0, error_rate=0.5)
    derived = build_artifact(
        run_id="01JABCDEFGHJKMNPQRSTVWXYZ0",
        created_at=plain_run.created_at,
        config=suite.config,
        dataset_hash=plain_run.dataset_hash,
        results=plain_run.cases,
        metrics=plain_run.metrics,
        duration_s=1.0,
        derived_from=plain_run.run_id,
        totals=totals,
    )

    assert derived.derived_from == plain_run.run_id
    assert derived.totals == totals
