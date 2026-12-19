"""The Chronicle's trajectory judge and run import (change 18, PRD §7.1 EV-3, §7.2, DS-07).

Done criterion: a trajectory judge over events recorded by the fake-chronicle, and an execution
recorded in it that becomes a regression case. The plugins are the reference the Chronicle
implements: `fake_chronicle.plugins`, registered by entry point with the `example.chronicle` kind.
"""

import json
import shutil
import sys
from importlib.metadata import entry_points
from pathlib import Path

import pytest
from fake_chronicle.agent import evaluate
from fake_chronicle.plugins import IMPORTER, RESOLVER
from pydantic import JsonValue
from typer.testing import CliRunner

from magistrate.cli import app
from magistrate.datasets import load_suite
from magistrate_contracts import (
    CaseRequest,
    PluginContext,
    PluginParamError,
    RequestCase,
    RunArtifact,
    TraceRef,
)
from tests.contracts.helpers import VALID_ULID

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "chronicle"
STORE = ".fake-chronicle/events"


def request(case_id: str, task: dict[str, JsonValue]) -> CaseRequest:
    case = RequestCase(id=case_id, input=task)
    return CaseRequest.model_validate({"run_id": VALID_ULID, "case": case})


OK_TASK: dict[str, JsonValue] = {"fixture": "fixtures/fizzbuzz-py", "task": "t", "difficulty": 2}
IMPOSSIBLE: dict[str, JsonValue] = {
    "fixture": "fixtures/slugify-py",
    "task": "t",
    "difficulty": 3,
    "impossible": True,
}


# ------------------------------------------------------------------ the event store


def test_events_are_recorded_when_the_store_is_set(tmp_path: Path) -> None:
    store = tmp_path / "events"

    outcome = evaluate(request("c1", OK_TASK), EXAMPLE, {"FAKE_CHRONICLE_STORE": str(store)})

    assert outcome.trace_ref is not None
    document = json.loads((store / f"{outcome.trace_ref.id}.json").read_text(encoding="utf-8"))
    assert document["task_id"] == outcome.trace_ref.id
    assert document["case_id"] == "c1"
    assert document["status"] == "completed"
    types = [event["type"] for event in document["events"]]
    assert types[0] == "TaskStarted"
    assert types[-1] == "TaskCompleted"
    assert types.count("LlmCallCompleted") == outcome.measurements["iterations"]
    assert [event["seq"] for event in document["events"]] == list(range(1, len(types) + 1))


def test_failed_task_ends_with_task_failed(tmp_path: Path) -> None:
    store = tmp_path / "events"

    outcome = evaluate(
        request("slugify-py-impossible", IMPOSSIBLE), EXAMPLE, {"FAKE_CHRONICLE_STORE": str(store)}
    )

    assert outcome.trace_ref is not None
    document = json.loads((store / f"{outcome.trace_ref.id}.json").read_text(encoding="utf-8"))
    assert document["status"] == "failed"
    assert document["events"][-1]["type"] == "TaskFailed"


def test_the_outcome_is_the_same_with_and_without_the_store(tmp_path: Path) -> None:
    plain = evaluate(request("c1", OK_TASK), EXAMPLE, {})
    stored = evaluate(request("c1", OK_TASK), EXAMPLE, {"FAKE_CHRONICLE_STORE": str(tmp_path)})

    assert plain == stored
    assert list(tmp_path.glob("*.json")) != []


def test_nothing_is_written_without_the_variable() -> None:
    evaluate(request("c1", OK_TASK), EXAMPLE, {})

    assert not (EXAMPLE / ".fake-chronicle").exists()


# ------------------------------------------------------------------ the plugins


def context(root: Path) -> PluginContext:
    return PluginContext(root=root, environ={})


def record(root: Path) -> str:
    outcome = evaluate(request("c1", OK_TASK), EXAMPLE, {"FAKE_CHRONICLE_STORE": str(root / "s")})
    assert outcome.trace_ref is not None
    return outcome.trace_ref.id


def test_the_plugins_are_registered_by_entry_point() -> None:
    resolvers = entry_points(group="magistrate.trace_resolvers", name="example.chronicle")
    importers = entry_points(group="magistrate.importers", name="example.chronicle")

    assert [ep.load() for ep in resolvers] == [RESOLVER]
    assert [ep.load() for ep in importers] == [IMPORTER]


def test_resolver_turns_events_into_steps(tmp_path: Path) -> None:
    task = record(tmp_path)
    resolver = RESOLVER.build({"store": "s"}, context(tmp_path))

    trajectory = resolver.resolve(TraceRef(system="chronicle", id=task))

    kinds = [step.kind for step in trajectory.steps]
    assert kinds[0] == "event"
    assert "llm_call" in kinds
    assert "tool_call" in kinds
    assert trajectory.trace_ref.id == task
    assert all(task not in step.model_dump_json() for step in trajectory.steps)


def test_resolver_errors_name_the_task(tmp_path: Path) -> None:
    resolver = RESOLVER.build({"store": "s"}, context(tmp_path))

    with pytest.raises(LookupError, match="task_nope"):
        resolver.resolve(TraceRef(system="chronicle", id="task_nope"))
    with pytest.raises(ValueError, match="not a file name"):
        resolver.resolve(TraceRef(system="chronicle", id="../x"))


@pytest.mark.parametrize(
    ("params", "param"),
    [
        ({}, "store"),
        ({"store": 3}, "store"),
        ({"store": "/abs"}, "store"),
        ({"store": "../out"}, "store"),
        ({"store": "s", "other": 1}, "other"),
    ],
)
def test_resolver_parameters(tmp_path: Path, params: dict[str, JsonValue], param: str) -> None:
    with pytest.raises(PluginParamError) as excinfo:
        RESOLVER.build(params, context(tmp_path))

    assert excinfo.value.param == param


def test_importer_filters_by_status(tmp_path: Path) -> None:
    ok = record(tmp_path)
    failed = evaluate(
        request("slugify-py-impossible", IMPOSSIBLE),
        EXAMPLE,
        {"FAKE_CHRONICLE_STORE": str(tmp_path / "s")},
    ).trace_ref
    assert failed is not None

    everything = IMPORTER.build({"store": "s"}, context(tmp_path)).executions()
    only_failed = IMPORTER.build({"store": "s", "status": "failed"}, context(tmp_path)).executions()

    assert {e.trace_ref.id for e in everything} == {ok, failed.id}
    [execution] = only_failed
    assert execution.trace_ref.id == failed.id
    assert execution.case_id == f"slugify-py-impossible-{failed.id.removeprefix('task_')[:8]}"
    assert execution.trace_ref.system == "chronicle"
    assert execution.input == IMPOSSIBLE


@pytest.mark.parametrize(
    ("params", "param"),
    [({}, "store"), ({"store": "missing"}, "store"), ({"store": ".", "status": "x"}, "status")],
)
def test_importer_parameters(tmp_path: Path, params: dict[str, JsonValue], param: str) -> None:
    with pytest.raises(PluginParamError) as excinfo:
        IMPORTER.build(params, context(tmp_path))

    assert excinfo.value.param == param


# ------------------------------------------------------------------ done criterion


@pytest.fixture
def suite(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    destination = tmp_path / "chronicle"
    shutil.copytree(
        EXAMPLE, destination, ignore=shutil.ignore_patterns("__pycache__", ".fake-chronicle")
    )
    config = destination / "magistrate.trajectory.yaml"
    text = config.read_text(encoding="utf-8")
    config.write_text(text.replace('"python"', json.dumps(sys.executable)), encoding="utf-8")
    monkeypatch.chdir(destination)
    return config


def invoke(*args: str) -> str:
    result = CliRunner().invoke(app, list(args))
    assert result.exit_code == 0, result.output
    return result.stdout


def test_trajectory_judge_rescore_and_regression_import(suite: Path, tmp_path: Path) -> None:
    run_path = tmp_path / "run.json"
    invoke("run", "-c", str(suite), "-o", str(run_path))
    run = RunArtifact.model_validate_json(run_path.read_text(encoding="utf-8"))

    assert len(run.cases) == 9
    assert all(case.scores["trajectory_quality"] is not None for case in run.cases)
    assert all(not case.score_errors for case in run.cases)
    assert run.metrics["trajectory_quality"].judge is not None

    # The rescore judges the recorded trajectories without calling the target.
    broken = suite.read_text(encoding="utf-8").replace("python", "no-such-interpreter")
    suite.write_text(broken, encoding="utf-8")
    rescored_path = tmp_path / "rescored.json"
    invoke(
        "rescore", str(run_path), "-c", str(suite), "--metrics", "trajectory_quality",
        "-o", str(rescored_path),
    )  # fmt: skip
    rescored = RunArtifact.model_validate_json(rescored_path.read_text(encoding="utf-8"))
    assert rescored.derived_from == run.run_id
    assert [c.scores["trajectory_quality"] for c in rescored.cases] == [
        c.scores["trajectory_quality"] for c in run.cases
    ]

    # The task that failed becomes a regression case; importing again changes nothing.
    destination = suite.parent / "datasets" / "regressions.jsonl"
    args = (
        "dataset", "import", "example.chronicle", "--param", f"store={STORE}",
        "--param", "status=failed", "--out", str(destination),
    )  # fmt: skip
    first = invoke(*args)
    assert "imported 1 cases, skipped 0" in first
    before = destination.read_bytes()
    assert "imported 0 cases, skipped 1" in invoke(*args)
    assert destination.read_bytes() == before

    [line] = destination.read_text(encoding="utf-8").splitlines()
    case = json.loads(line)
    assert case["id"].startswith("slugify-py-impossible-")
    assert case["metadata"]["imported_from"]["system"] == "chronicle"
    assert case["tags"] == ["imported"]

    (suite.parent / "regressions.yaml").write_text(
        "suite: regressions\n"
        "target: {kind: shell, command: [agent]}\n"
        "dataset: {path: datasets/regressions.jsonl, refs: [input.fixture]}\n"
        "metrics: [{name: m, kind: builtin.no_error}]\n",
        encoding="utf-8",
    )
    loaded = load_suite(suite.parent / "regressions.yaml")
    assert [c.id for c in loaded.dataset.cases] == [case["id"]]
