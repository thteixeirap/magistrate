"""`magistrate dataset validate`."""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from magistrate.cli import app
from tests.datasets.helpers import chronicle_suite, suite_config, write
from tests.test_cli import plain

runner = CliRunner()


def test_valid_suite(tmp_path: Path) -> None:
    config = chronicle_suite(tmp_path / "suite")

    result = runner.invoke(app, ["dataset", "validate", "--config", str(config)])

    assert result.exit_code == 0, result.output
    output = plain(result.stdout)
    assert "chronicle-coding-tasks" in output
    assert "evals/datasets/coding-tasks.yaml" in output
    assert "cases         1" in output
    assert "refs          1 (2 files)" in output
    assert "dataset_hash  sha256:" in output


def test_json_output_matches_human_output(tmp_path: Path) -> None:
    config = chronicle_suite(tmp_path)

    human = runner.invoke(app, ["dataset", "validate", "-c", str(config)])
    result = runner.invoke(app, ["dataset", "validate", "-c", str(config), "--json"])

    assert result.exit_code == 0
    summary = json.loads(result.stdout)
    assert summary == {
        "suite": "chronicle-coding-tasks",
        "dataset_path": "evals/datasets/coding-tasks.yaml",
        "cases": 1,
        "total_cases": 1,
        "refs": 1,
        "files": 2,
        "dataset_hash": summary["dataset_hash"],
    }
    assert summary["dataset_hash"] in plain(human.stdout)


def test_invalid_dataset_lists_every_problem(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    write(
        tmp_path / "cases.jsonl",
        '{"id": "a", "input": {}}\n{"id": "b", "input": {},,}\n{"id": "a", "input": {}}\n',
    )
    write(tmp_path / "magistrate.yaml", suite_config())

    result = runner.invoke(app, ["dataset", "validate"])

    assert result.exit_code == 1
    assert result.stdout == ""
    lines = plain(result.stderr).splitlines()
    assert lines[0] == "error: 2 problems found"
    assert lines[1] == "  cases.jsonl:1: [a] id: id 'a' is repeated at lines 1, 3"
    assert lines[2].startswith("  cases.jsonl:2: invalid JSON")
    assert "Traceback" not in result.output


def test_missing_config_shows_searched_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(app, ["dataset", "validate"])

    assert result.exit_code == 1
    assert plain(result.stderr).splitlines() == [
        "error: 1 problem found",
        "  magistrate.yaml: file not found",
    ]


def test_unknown_option_is_a_usage_error() -> None:
    result = runner.invoke(app, ["dataset", "validate", "--nope"])

    assert result.exit_code == 2


def test_dataset_without_command_shows_help() -> None:
    result = runner.invoke(app, ["dataset"])

    assert "validate" in plain(result.output)
