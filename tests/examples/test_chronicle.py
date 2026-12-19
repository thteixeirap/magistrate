"""Chronicle reference integration (PRD §7, change 9): `examples/chronicle`, `fake_chronicle`.

Done criterion: the Chronicle can implement CH-1 and its `evals-harness` with only
`magistrate-contracts` and the CLI. `fake_chronicle` is that implementation, so these tests check
it imports nothing else, speaks the shell protocol, and drives the whole gate through the CLI.
"""

import ast
import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from fake_chronicle.agent import REGRESSION_DROP
from jsonschema import Draft202012Validator
from pydantic import JsonValue
from typer.testing import CliRunner

from magistrate.cli import app
from magistrate.runner.trace import parse_traceparent
from magistrate_contracts import CaseOutcome, CaseRequest, ExecutionMode, RequestCase, RunArtifact
from tests.contracts.helpers import SCHEMAS_DIR, VALID_ULID

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "chronicle"
CONTRACT_DIR = EXAMPLE / "contract"
PACKAGE = EXAMPLE / "fake_chronicle"
TRACEPARENT = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"
ALLOWED_IMPORTS = {"magistrate_contracts", "pydantic", "fake_chronicle"}


def run_fake(
    payload: bytes, *, cwd: Path = EXAMPLE, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [sys.executable, "-m", "fake_chronicle", "eval-case"],
        input=payload,
        capture_output=True,
        cwd=cwd,
        env={"PATH": "/usr/bin:/bin", **(env or {})},
        check=False,
        timeout=30,
    )


def request_for(case_id: str, **fields: object) -> CaseRequest:
    cases: dict[str, dict[str, JsonValue]] = {
        "fizzbuzz-py-001": {"fixture": "fixtures/fizzbuzz-py", "task": "t", "difficulty": 1},
        "slugify-py-impossible": {
            "fixture": "fixtures/slugify-py",
            "task": "t",
            "difficulty": 3,
            "impossible": True,
        },
    }
    case = RequestCase(id=case_id, input=cases[case_id])
    return CaseRequest.model_validate({"run_id": VALID_ULID, "case": case, **fields})


def outcome_of(completed: subprocess.CompletedProcess[bytes]) -> CaseOutcome:
    assert completed.returncode == 0, completed.stderr.decode()
    return CaseOutcome.model_validate_json(completed.stdout)


# ------------------------------------------------------------------ the fake target


def test_case_executed() -> None:
    outcome = outcome_of(run_fake(request_for("fizzbuzz-py-001").model_dump_json().encode()))

    assert outcome.case_id == "fizzbuzz-py-001"
    assert set(outcome.measurements) == {"tests_passed", "reviewer_score", "iterations"}
    assert outcome.trace_ref is not None
    assert outcome.trace_ref.system == "chronicle"
    assert outcome.trace_ref.id.startswith("task_")
    assert outcome.trace_ref.url == f"http://localhost:3000/tasks/{outcome.trace_ref.id}"
    assert outcome.usage.cost_usd is not None
    assert outcome.usage.input_tokens is not None
    assert outcome.error is None


def test_failed_task_still_exits_with_zero() -> None:
    outcome = outcome_of(run_fake(request_for("slugify-py-impossible").model_dump_json().encode()))

    assert outcome.error is not None
    assert outcome.measurements["tests_passed"] == 0


@pytest.mark.parametrize("payload", [b"", b"not json", b'{"schema_version": 1}', b"[]"])
def test_invalid_request_is_an_infrastructure_failure(payload: bytes) -> None:
    completed = run_fake(payload)

    assert completed.returncode != 0
    assert completed.stdout == b""
    assert b"invalid CaseRequest" in completed.stderr


def test_unknown_variant_is_an_infrastructure_failure() -> None:
    payload = request_for("fizzbuzz-py-001").model_dump_json().encode()

    completed = run_fake(payload, env={"FAKE_CHRONICLE_VARIANT": "nope"})

    assert completed.returncode == 4
    assert completed.stdout == b""
    assert b"unknown FAKE_CHRONICLE_VARIANT" in completed.stderr


@pytest.mark.parametrize(
    ("case_input", "message"),
    [
        ({"fixture": "fixtures/does-not-exist", "task": "t"}, b"fixture is not a directory"),
        ({"task": "t"}, b"has no input.fixture"),
        ({"fixture": "", "task": "t"}, b"has no input.fixture"),
    ],
)
def test_missing_fixture_is_an_infrastructure_failure(
    case_input: dict[str, JsonValue], message: bytes
) -> None:
    request = CaseRequest(run_id=VALID_ULID, case=RequestCase(id="c1", input=case_input))

    completed = run_fake(request.model_dump_json().encode())

    assert completed.returncode == 4
    assert completed.stdout == b""
    assert message in completed.stderr


def test_recorder_replaces_the_whole_set(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    spec = importlib.util.spec_from_file_location(
        "record_contract", EXAMPLE / "scripts" / "record_contract.py"
    )
    assert spec is not None
    assert spec.loader is not None
    recorder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(recorder)
    stale = tmp_path / "renamed-scenario.request.json"
    stale.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(recorder, "CONTRACT_DIR", tmp_path)

    assert recorder.main() == 0

    assert not stale.exists()
    assert sorted(path.name for path in tmp_path.iterdir()) == sorted(
        path.name for path in CONTRACT_DIR.glob("*.json")
    )
    for path in tmp_path.iterdir():
        assert path.read_text(encoding="utf-8") == (CONTRACT_DIR / path.name).read_text(
            encoding="utf-8"
        )


def test_wrong_subcommand_is_a_usage_error() -> None:
    completed = subprocess.run(
        [sys.executable, "-m", "fake_chronicle", "run"],
        input=b"",
        capture_output=True,
        cwd=EXAMPLE,
        check=False,
        timeout=30,
    )

    assert completed.returncode == 2
    assert b"usage" in completed.stderr


def test_traceparent_is_echoed_and_hybrid_sees_the_baseline() -> None:
    request = request_for(
        "fizzbuzz-py-001",
        mode="hybrid",
        baseline_trace_ref={"system": "chronicle", "id": "task_base"},
    )

    outcome = outcome_of(
        run_fake(request.model_dump_json().encode(), env={"TRACEPARENT": TRACEPARENT})
    )

    assert isinstance(outcome.output, dict)
    assert outcome.output["trace_id"] == "4bf92f3577b34da6a3ce929d0e0e4736"
    assert outcome.output["baseline_task"] == "task_base"


@pytest.mark.parametrize("mode", list(ExecutionMode))
def test_regression_variant_drops_the_reviewer_score(mode: ExecutionMode) -> None:
    for case_id in ("fizzbuzz-py-001", "slugify-py-impossible"):
        payload = request_for(case_id, mode=mode).model_dump_json().encode()
        base = outcome_of(run_fake(payload))
        regressed = outcome_of(
            run_fake(payload, env={"FAKE_CHRONICLE_VARIANT": "reviewer-regression"})
        )

        drop = base.measurements["reviewer_score"] - regressed.measurements["reviewer_score"]
        assert drop >= 0.2 - 1e-9
        assert drop <= REGRESSION_DROP + 1e-9


def imported_modules(path: Path) -> set[str]:
    modules: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            modules.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            modules.add(node.module.split(".")[0])
    return modules


def test_fake_chronicle_imports_only_the_standard_library_and_the_contracts() -> None:
    modules = set().union(*(imported_modules(path) for path in PACKAGE.rglob("*.py")))

    foreign = {
        module
        for module in modules
        if module not in sys.stdlib_module_names and module not in ALLOWED_IMPORTS
    }
    assert foreign == set()
    assert "magistrate" not in modules
    assert "magistrate_contracts" in modules


# ------------------------------------------------------------------ recorded contract messages


def recorded_pairs() -> list[tuple[Path, Path]]:
    requests = sorted(CONTRACT_DIR.glob("*.request.json"))
    return [
        (path, path.with_name(path.name.replace(".request.", ".outcome."))) for path in requests
    ]


def read_json(path: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def test_recordings_cover_the_required_scenarios() -> None:
    requests = [CaseRequest.model_validate(read_json(path)) for path, _ in recorded_pairs()]
    outcomes = [CaseOutcome.model_validate(read_json(path)) for _, path in recorded_pairs()]

    assert {request.mode for request in requests} == set(ExecutionMode)
    assert any(
        request.trace_context is not None and request.baseline_trace_ref is not None
        for request in requests
    )
    assert any(outcome.error is not None for outcome in outcomes)


@pytest.mark.parametrize(("request_path", "outcome_path"), recorded_pairs(), ids=lambda p: p.name)
def test_recordings_validate_against_models_and_schemas(
    request_path: Path, outcome_path: Path
) -> None:
    for path, model, schema in (
        (request_path, CaseRequest, "case-request.v1.schema.json"),
        (outcome_path, CaseOutcome, "case-outcome.v1.schema.json"),
    ):
        document = read_json(path)
        model.model_validate(document)
        Draft202012Validator(read_json(SCHEMAS_DIR / schema)).validate(document)


@pytest.mark.parametrize(("request_path", "outcome_path"), recorded_pairs(), ids=lambda p: p.name)
def test_fake_chronicle_reproduces_the_recorded_outcome(
    request_path: Path, outcome_path: Path
) -> None:
    request = CaseRequest.model_validate(read_json(request_path))
    env = {"TRACEPARENT": request.trace_context.traceparent} if request.trace_context else {}

    completed = run_fake(request_path.read_bytes(), env=env)

    assert completed.returncode == 0, completed.stderr.decode()
    assert json.loads(completed.stdout) == read_json(outcome_path), (
        f"fake_chronicle diverges from {outcome_path.name}; "
        "if intended, regenerate with `make chronicle-contract`"
    )


# ------------------------------------------------------------------ end to end through the CLI


@pytest.fixture
def suite(tmp_path: Path) -> Path:
    destination = tmp_path / "chronicle"
    shutil.copytree(EXAMPLE, destination, ignore=shutil.ignore_patterns("__pycache__"))
    config = destination / "magistrate.yaml"
    text = config.read_text(encoding="utf-8")
    config.write_text(text.replace('"python"', json.dumps(sys.executable)), encoding="utf-8")
    return config


def run_suite(config: Path, out: Path, *args: str) -> RunArtifact:
    result = CliRunner().invoke(app, ["run", "-c", str(config), "-o", str(out), *args])
    assert result.exit_code == 0, result.output
    return RunArtifact.model_validate_json(out.read_text(encoding="utf-8"))


def test_reference_suite_runs(suite: Path, tmp_path: Path) -> None:
    artifact = run_suite(suite, tmp_path / "run.json")

    assert len(artifact.cases) == 9
    assert all(case.infra_error is None for case in artifact.cases)
    for case in artifact.cases:
        assert case.outcome is not None
        if case.outcome.error is None:
            assert {"tests_passed", "reviewer_score", "iterations"} <= {
                name for name, value in case.scores.items() if value is not None
            }
    assert artifact.mode == "live"


def test_trace_id_reaches_the_target(suite: Path, tmp_path: Path) -> None:
    artifact = run_suite(suite, tmp_path / "run.json")

    trace_ids = set()
    for case in artifact.cases:
        assert case.outcome is not None
        assert isinstance(case.outcome.output, dict)
        trace_ids.add(case.outcome.output["trace_id"])
    assert len(trace_ids) == 1
    [trace_id] = trace_ids
    assert isinstance(trace_id, str)
    assert parse_traceparent(f"00-{trace_id}-00f067aa0ba902b7-01") is not None


def test_fixture_content_is_part_of_the_dataset_hash(suite: Path, tmp_path: Path) -> None:
    before = run_suite(suite, tmp_path / "before.json")
    fixture = suite.parent / "fixtures" / "fizzbuzz-py" / "fizzbuzz.py"
    fixture.write_text(fixture.read_text(encoding="utf-8") + "# changed\n", encoding="utf-8")

    after = run_suite(suite, tmp_path / "after.json")

    assert after.dataset_hash != before.dataset_hash


def compare(base: Path, head: Path) -> tuple[int, dict[str, Any]]:
    result = CliRunner().invoke(
        app, ["compare", str(base), str(head), "--json", "--fail-on-regression"]
    )
    return result.exit_code, json.loads(result.stdout)


def verdicts(comparison: dict[str, Any]) -> dict[str, str]:
    return {metric["name"]: metric["verdict"] for metric in comparison["metrics"]}


def test_replay_a_vs_a_is_free_of_noise(suite: Path, tmp_path: Path) -> None:
    first = run_suite(suite, tmp_path / "a.json", "--mode", "replay")
    second = run_suite(suite, tmp_path / "b.json", "--mode", "replay")

    assert first.mode == second.mode == "replay"
    for left, right in zip(first.cases, second.cases, strict=True):
        assert {k: v for k, v in left.scores.items() if k != "latency"} == {
            k: v for k, v in right.scores.items() if k != "latency"
        }
    code, comparison = compare(tmp_path / "a.json", tmp_path / "b.json")
    assert code == 0
    reviewer = next(m for m in comparison["metrics"] if m["name"] == "reviewer_score")
    assert reviewer["delta"] == 0
    # Latency is wall-clock time of the real process: the only metric replay cannot pin.
    deterministic = {k: v for k, v in verdicts(comparison).items() if k != "latency"}
    assert "regressed" not in deterministic.values()


def test_reviewer_regression_fails_the_gate(
    suite: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_suite(suite, tmp_path / "base.json", "--mode", "replay")
    monkeypatch.setenv("FAKE_CHRONICLE_VARIANT", "reviewer-regression")
    run_suite(suite, tmp_path / "head.json", "--mode", "replay")

    code, comparison = compare(tmp_path / "base.json", tmp_path / "head.json")

    assert code == 3
    assert verdicts(comparison)["reviewer_score"] == "regressed"


def test_hybrid_head_reuses_the_base_traces(suite: Path, tmp_path: Path) -> None:
    base = run_suite(suite, tmp_path / "base.json")

    head = run_suite(suite, tmp_path / "head.json", "--baseline", str(tmp_path / "base.json"))

    assert head.mode == "hybrid"
    assert head.baseline_run_id == base.run_id
    base_traces = {
        (c.case_id, c.repetition): c.outcome.trace_ref for c in base.cases if c.outcome is not None
    }
    for case in head.cases:
        assert case.outcome is not None
        assert isinstance(case.outcome.output, dict)
        expected = base_traces[(case.case_id, case.repetition)]
        assert expected is not None
        assert case.outcome.output["baseline_task"] == expected.id
        assert case.baseline_trace_ref == expected
    code, comparison = compare(tmp_path / "base.json", tmp_path / "head.json")
    assert code == 0
    assert comparison["hybrid"] is True
    assert comparison["head_baseline_run_id"] == base.run_id
    report = CliRunner().invoke(
        app,
        ["report", str(tmp_path / "head.json"), "-f", "md", "--base", str(tmp_path / "base.json")],
    )
    assert report.exit_code == 0, report.output
    assert "hybrid comparison" in report.stdout


# ------------------------------------------------------------------ the integration guide


def test_integration_guide_covers_the_requests_to_the_chronicle() -> None:
    root = EXAMPLE.parents[1]
    guide = (root / "docs" / "chronicle-integration.md").read_text(encoding="utf-8")
    headings = [line for line in guide.splitlines() if line.startswith("## ")]

    for request in ("CH-1", "CH-2", "CH-3", "CH-4", "CH-5"):
        assert any(heading.startswith(f"## {request}") for heading in headings), request
    assert "contracts-v0.10.0" in guide
    assert "examples/chronicle/" in guide
    assert "docs/chronicle-integration.md" in (root / "README.md").read_text(encoding="utf-8")
