"""The trajectory judge: `include_trajectory` end to end (RSC-03, ADR-0018)."""

import asyncio
import json
from pathlib import Path

import pytest

from magistrate.judge.clients import JudgeClient, JudgeReply
from magistrate.judge.metric import JudgeMetric
from magistrate.judge.params import JudgeParams
from magistrate.judge.prompt import JudgeRequest
from magistrate.judge.rubric import LoadedRubric
from magistrate.metrics.base import BuildContext, Sample
from magistrate.metrics.builtin import BUILTINS
from magistrate.metrics.registry import JUDGE_KIND, MetricRegistry
from magistrate.metrics.resolve import MetricConfigError
from magistrate.rescore import RescoreResult, rescore_run
from magistrate.runner.execute import run_suite
from magistrate_contracts import (
    CaseOutcome,
    CaseRequest,
    Executed,
    RunArtifact,
    TargetResult,
    TraceRef,
)
from tests.judge.helpers import (
    RUBRIC_YAML,
    ScriptedProvider,
    constant,
    judge_metric,
    registry_with,
    write_rubric,
)
from tests.runner.helpers import FakeClock, FakeTarget, Script, fake_factory, make_cases, make_suite

TRAJECTORY_RUBRIC = RUBRIC_YAML + "include_trajectory: true\n"
RESOLVERS: dict[str, object] = {
    "chronicle": {"kind": "builtin.directory", "params": {"path": "traces"}}
}


class CapturingClient:
    def __init__(self) -> None:
        self.requests: list[JudgeRequest] = []

    async def judge(self, request: JudgeRequest, sample: Sample, /) -> JudgeReply:
        self.requests.append(request)
        return JudgeReply(
            verdict={"score": 4, "rationale": "fine"}, model="m", source="fake", input_tokens=1
        )

    async def aclose(self) -> None:
        return None


def capturing_registry(client: CapturingClient) -> MetricRegistry:
    def factory(params: JudgeParams, rubric: LoadedRubric, context: BuildContext) -> JudgeClient:
        return client

    metric = JudgeMetric(client_factory=factory)
    return MetricRegistry([], builtins={**BUILTINS, JUDGE_KIND: metric})


def write_traces(root: Path, count: int, *, prefix: str = "t") -> None:
    (root / "traces").mkdir(exist_ok=True)
    for i in range(count):
        document = {
            "trace_ref": {"system": "chronicle", "id": f"{prefix}{i}"},
            "steps": [
                {"kind": "tool_call", "name": "run_tests", "output": {"n": i}},
                {"kind": "message", "output": "done"},
            ],
        }
        (root / "traces" / f"{prefix}{i}.json").write_text(json.dumps(document), encoding="utf-8")


def tracing(prefix: str) -> Script:
    def script(request: CaseRequest, attempt: int) -> TargetResult:
        n = request.case.input["n"]
        return Executed(
            CaseOutcome(
                case_id=request.case.id,
                output={"tool": "create_refund"},
                trace_ref=TraceRef(system="chronicle", id=f"{prefix}{n}"),
            )
        )

    return script


with_trace = tracing("t")


def without_trace(request: CaseRequest, attempt: int) -> TargetResult:
    return Executed(CaseOutcome(case_id=request.case.id, output={"tool": "create_refund"}))


def run(
    root: Path,
    registry: MetricRegistry | None,
    *,
    mode: str = "fake",
    script: Script = with_trace,
    resolvers: dict[str, object] | None = RESOLVERS,
    count: int = 2,
) -> RunArtifact:
    metric = judge_metric(recordings="rec/quality.jsonl", judge={"mode": mode})
    suite = make_suite(
        make_cases(count), root=root.resolve(), metrics=[metric], trace_resolvers=resolvers
    )
    return asyncio.run(
        run_suite(
            suite,
            environ={},
            clock=FakeClock(),
            target_factory=fake_factory(FakeTarget(script)),
            registry=registry,
        )
    )


def test_the_request_has_the_steps_of_the_trajectory(tmp_path: Path) -> None:
    write_rubric(tmp_path, TRAJECTORY_RUBRIC)
    write_traces(tmp_path, 2)
    client = CapturingClient()

    artifact = run(tmp_path, capturing_registry(client))

    assert len(client.requests) == 2
    user = client.requests[0].user
    assert user.index("<input>") < user.index("<trajectory>") < user.index("<output>")
    assert '"name":"run_tests"' in user
    assert [case.scores["quality"] for case in artifact.cases] == [4, 4]
    assert all(not case.score_errors for case in artifact.cases)


def test_outcome_without_trace_ref_is_a_score_error_and_the_judge_is_not_called(
    tmp_path: Path,
) -> None:
    write_rubric(tmp_path, TRAJECTORY_RUBRIC)
    write_traces(tmp_path, 2)
    client = CapturingClient()

    artifact = run(tmp_path, capturing_registry(client), script=without_trace)

    assert client.requests == []
    assert [case.scores["quality"] for case in artifact.cases] == [None, None]
    assert "trace_ref" in artifact.cases[0].score_errors["quality"]


def test_missing_trajectory_is_a_score_error_for_that_pair_only(tmp_path: Path) -> None:
    write_rubric(tmp_path, TRAJECTORY_RUBRIC)
    write_traces(tmp_path, 2)
    (tmp_path / "traces" / "t1.json").unlink()
    client = CapturingClient()

    artifact = run(tmp_path, capturing_registry(client))

    assert artifact.cases[0].scores["quality"] == 4
    assert artifact.cases[1].scores["quality"] is None
    assert "traces/t1.json" in artifact.cases[1].score_errors["quality"]
    assert len(client.requests) == 1


def test_suite_without_resolvers_does_not_start(tmp_path: Path) -> None:
    write_rubric(tmp_path, TRAJECTORY_RUBRIC)

    with pytest.raises(MetricConfigError) as excinfo:
        run(tmp_path, capturing_registry(CapturingClient()), resolvers=None)

    [issue] = excinfo.value.issues
    assert issue.field == "metrics[0].rubric"
    assert "trace_resolvers" in issue.message


def test_rubric_without_trajectory_never_touches_the_resolvers(tmp_path: Path) -> None:
    write_rubric(tmp_path)
    write_traces(tmp_path, 2)
    client = CapturingClient()

    run(tmp_path, capturing_registry(client), script=without_trace)

    assert all("<trajectory>" not in request.user for request in client.requests)
    assert len(client.requests) == 2


def test_replay_finds_what_live_recorded(tmp_path: Path) -> None:
    write_rubric(tmp_path, TRAJECTORY_RUBRIC)
    write_traces(tmp_path, 2)
    write_traces(tmp_path, 2, prefix="u")
    provider = ScriptedProvider(lambda request: constant(3))

    live = run(tmp_path, registry_with(provider), mode="live")
    # The second run points at other trace ids with the same steps: same request hashes.
    replay = run(tmp_path, None, mode="replay", script=tracing("u"))

    assert len(provider.calls) == 2
    assert [case.scores["quality"] for case in live.cases] == [3, 3]
    assert [case.scores["quality"] for case in replay.cases] == [3, 3]
    assert {case.score_details["quality"].judge.source for case in replay.cases} == {"replay"}  # type: ignore[union-attr]


# ------------------------------------------------------------------ rescore (EV-3)


def record_without_judge(root: Path, count: int = 2) -> RunArtifact:
    suite = make_suite(make_cases(count), root=root.resolve())
    return asyncio.run(
        run_suite(
            suite,
            environ={},
            clock=FakeClock(),
            target_factory=fake_factory(FakeTarget(with_trace)),
        )
    )


def rescore_with(root: Path, source: RunArtifact, resolvers: dict[str, object]) -> RescoreResult:
    metric = judge_metric(recordings="rec/quality.jsonl", judge={"mode": "fake"})
    suite = make_suite(
        make_cases(len(source.cases)),
        root=root.resolve(),
        metrics=[{"name": "exact", "kind": "builtin.exact_match"}, metric],
        trace_resolvers=resolvers,
    )
    client = CapturingClient()
    return asyncio.run(
        rescore_run(
            source,
            suite,
            metric_names=["quality"],
            registry=capturing_registry(client),
            environ={},
        )
    )


def test_rescore_judges_the_recorded_trajectories(tmp_path: Path) -> None:
    write_rubric(tmp_path, TRAJECTORY_RUBRIC)
    write_traces(tmp_path, 2)
    source = record_without_judge(tmp_path)

    result = rescore_with(tmp_path, source, RESOLVERS)

    assert [case.scores["quality"] for case in result.artifact.cases] == [4, 4]
    assert result.artifact.derived_from == source.run_id


def test_rescore_with_a_misconfigured_resolver_fails_before_scoring(tmp_path: Path) -> None:
    write_rubric(tmp_path, TRAJECTORY_RUBRIC)
    source = record_without_judge(tmp_path)
    bad: dict[str, object] = {"chronicle": {"kind": "builtin.directory", "params": {}}}

    with pytest.raises(MetricConfigError) as excinfo:
        rescore_with(tmp_path, source, bad)

    fields = [issue.field for issue in excinfo.value.issues]
    assert "trace_resolvers.chronicle.params.path" in fields


def test_run_with_a_misconfigured_resolver_does_not_start_and_names_the_field(
    tmp_path: Path,
) -> None:
    write_rubric(tmp_path, TRAJECTORY_RUBRIC)
    target = FakeTarget(with_trace)
    metric = judge_metric(judge={"mode": "fake"})
    suite = make_suite(
        make_cases(1),
        root=tmp_path.resolve(),
        metrics=[metric],
        trace_resolvers={"chronicle": {"kind": "builtin.directory"}},
    )

    with pytest.raises(MetricConfigError, match=r"trace_resolvers\.chronicle\.params\.path"):
        asyncio.run(
            run_suite(suite, environ={}, clock=FakeClock(), target_factory=fake_factory(target))
        )

    assert target.requests == []
