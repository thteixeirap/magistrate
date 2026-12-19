"""`magistrate dataset import` (DS-07)."""

import json
from collections.abc import Mapping
from pathlib import Path

import pytest
from pydantic import JsonValue
from typer.testing import CliRunner

from magistrate import cli_dataset
from magistrate.cli import app
from magistrate.plugins import EntryPointRegistry
from magistrate_contracts import (
    PluginContext,
    PluginParamError,
    RecordedExecution,
    RunImporterPlugin,
)
from tests.test_cli import plain

runner = CliRunner()
REF = {"system": "chronicle", "id": "task_01"}


@pytest.fixture
def runs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    lines = [
        {"trace_ref": REF, "input": {"task": "a"}, "output": "wrong"},
        {"trace_ref": {"system": "chronicle", "id": "task_02"}, "input": {"task": "b"}},
    ]
    path = tmp_path / "runs.jsonl"
    path.write_text("\n".join(json.dumps(line) for line in lines) + "\n", encoding="utf-8")
    return path


def invoke(*args: str) -> tuple[int, str, str]:
    result = runner.invoke(app, ["dataset", "import", *args])
    return result.exit_code, plain(result.stdout), plain(result.stderr)


def test_imports_cases_with_tags_and_origin(runs: Path) -> None:
    code, out, _ = invoke(
        "builtin.jsonl", "--param", "path=runs.jsonl", "--out", "ds/r.jsonl", "--tag", "batch"
    )

    assert code == 0
    assert "imported 2 cases, skipped 0" in out
    lines = [json.loads(x) for x in (runs.parent / "ds" / "r.jsonl").read_text().splitlines()]
    assert [line["id"] for line in lines] == ["chronicle-task_01", "chronicle-task_02"]
    assert lines[0]["tags"] == ["batch", "imported"]
    assert lines[0]["metadata"]["imported_from"] == REF


def test_repeating_the_import_skips_everything(runs: Path) -> None:
    args = ("builtin.jsonl", "--param", "path=runs.jsonl", "--out", "r.jsonl")
    invoke(*args)
    before = (runs.parent / "r.jsonl").read_bytes()

    code, out, _ = invoke(*args)

    assert code == 0
    assert "imported 0 cases, skipped 2" in out
    assert (runs.parent / "r.jsonl").read_bytes() == before


def test_dry_run_prints_json_lines_and_creates_nothing(runs: Path) -> None:
    code, out, _ = invoke(
        "builtin.jsonl", "--param", "path=runs.jsonl", "--out", "r.jsonl", "--dry-run"
    )

    assert code == 0
    assert [json.loads(line)["id"] for line in out.splitlines()] == [
        "chronicle-task_01",
        "chronicle-task_02",
    ]
    assert not (runs.parent / "r.jsonl").exists()


def test_expected_from_output(runs: Path) -> None:
    invoke(
        "builtin.jsonl", "--param", "path=runs.jsonl", "--out", "r.jsonl", "--expected-from-output"
    )

    first = json.loads((runs.parent / "r.jsonl").read_text().splitlines()[0])
    assert first["expected"] == "wrong"


@pytest.mark.parametrize("bad", [["--param", "path"], ["--param", "=x"]])
def test_malformed_param_is_a_usage_error(runs: Path, bad: list[str]) -> None:
    code, _, err = invoke("builtin.jsonl", *bad, "--out", "r.jsonl")

    assert code == 2
    assert "key=value" in err


def test_repeated_param_is_a_usage_error(runs: Path) -> None:
    code, _, err = invoke(
        "builtin.jsonl", "--param", "path=a", "--param", "path=b", "--out", "r.jsonl"
    )

    assert code == 2
    assert "more than once" in err


def test_unknown_importer_exits_1(runs: Path) -> None:
    code, _, err = invoke("builtin.jsonll", "--out", "r.jsonl")

    assert code == 1
    assert "builtin.jsonll" in err
    assert "did you mean 'builtin.jsonl'" in err


def test_refused_parameter_exits_1_naming_it(runs: Path) -> None:
    code, _, err = invoke("builtin.jsonl", "--out", "r.jsonl")

    assert code == 1
    assert "'path'" in err


def test_invalid_line_and_yaml_destination_exit_1(runs: Path) -> None:
    runs.write_text('{"input": {}}\n', encoding="utf-8")
    code, _, err = invoke("builtin.jsonl", "--param", "path=runs.jsonl", "--out", "r.jsonl")
    assert code == 1
    assert "runs.jsonl:1: trace_ref" in err

    runs.write_text(json.dumps({"trace_ref": REF, "input": {}}) + "\n", encoding="utf-8")
    code, _, err = invoke("builtin.jsonl", "--param", "path=runs.jsonl", "--out", "r.yaml")
    assert code == 1
    assert "only JSONL" in err


def test_plugin_importer_through_the_registry(runs: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    class Plugin:
        def build(self, params: Mapping[str, JsonValue], context: PluginContext, /) -> "Plugin":
            if params.get("status") not in {"failed", "completed"}:
                raise PluginParamError("status", "must be failed or completed")
            return self

        def executions(self) -> list[RecordedExecution]:
            return [RecordedExecution.model_validate({"trace_ref": REF, "input": {"q": 1}})]

    plugin: RunImporterPlugin = Plugin()
    registry = EntryPointRegistry[RunImporterPlugin](
        "magistrate.importers", "run importer", builtins={"acme.x": plugin}
    )
    monkeypatch.setattr(cli_dataset, "importer_registry", lambda: registry)

    code, out, _ = invoke("acme.x", "--param", "status=failed", "--out", "r.jsonl")
    assert code == 0
    assert "imported 1 cases" in out

    code, _, err = invoke("acme.x", "--param", "status=nope", "--out", "r2.jsonl")
    assert code == 1
    assert "'status'" in err
