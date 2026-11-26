"""Done criterion of the change (PRD §12, change 3): `examples/simple-agent` runs 50 cases in
parallel with retry, via Python and via shell, and both runs agree case by case, scores included.
"""

import json
import shutil
import sys
from pathlib import Path

import pytest
from simple_agent.flaky import is_chosen
from typer.testing import CliRunner

from magistrate.cli import app
from magistrate_contracts import RunArtifact

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "simple-agent"
FLAKY_RATE = 0.3


def copy_example(destination: Path) -> Path:
    shutil.copytree(EXAMPLE, destination, ignore=shutil.ignore_patterns("__pycache__"))
    shell_config = destination / "magistrate.shell.yaml"
    # The interpreter of the test run, so the shell target does not depend on PATH.
    text = shell_config.read_text(encoding="utf-8")
    shell_config.write_text(text.replace('"python"', json.dumps(sys.executable)), encoding="utf-8")
    return destination


def run_suite(config: Path, out: Path) -> RunArtifact:
    result = CliRunner().invoke(app, ["run", "-c", str(config), "-o", str(out), "--json"])
    assert result.exit_code == 0, result.output
    return RunArtifact.model_validate_json(out.read_text(encoding="utf-8"))


def test_fifty_cases_via_python_and_via_shell(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    suite = copy_example(tmp_path / "simple-agent")
    markers = {name: tmp_path / f"markers-{name}" for name in ("python", "shell")}
    artifacts: dict[str, RunArtifact] = {}
    for name, marker_dir in markers.items():
        marker_dir.mkdir()
        monkeypatch.setenv("SIMPLE_AGENT_FLAKY_DIR", str(marker_dir))
        monkeypatch.setenv("SIMPLE_AGENT_FLAKY_RATE", str(FLAKY_RATE))
        artifacts[name] = run_suite(suite / f"magistrate.{name}.yaml", tmp_path / f"{name}.json")

    case_ids = [case.case_id for case in artifacts["shell"].cases]
    expected_retried = {
        f"{case_id}.0.failed" for case_id in case_ids if is_chosen(case_id, 0, FLAKY_RATE)
    }
    assert expected_retried, "the flaky rate must make some first attempts fail"
    for name, artifact in artifacts.items():
        assert len(artifact.cases) == 50
        assert all(case.infra_error is None for case in artifact.cases), name
        assert artifact.totals.error_rate == 0
        # Every chosen pair failed its first attempt (marker) and still has an outcome.
        assert {path.name for path in markers[name].iterdir()} == expected_retried
    python_outputs = [case.outcome.output for case in artifacts["python"].cases if case.outcome]
    shell_outputs = [case.outcome.output for case in artifacts["shell"].cases if case.outcome]
    assert [c.case_id for c in artifacts["python"].cases] == case_ids
    assert python_outputs == shell_outputs
    assert artifacts["python"].dataset_hash == artifacts["shell"].dataset_hash
    # The agent picks the wrong tool in 4 of the 50 cases on purpose (examples/simple-agent).
    for artifact in artifacts.values():
        assert artifact.aggregates["tool_correct"].n == 50
        assert artifact.aggregates["tool_correct"].mean == pytest.approx(46 / 50)
        assert artifact.aggregates["no_error"].mean == 1
        assert artifact.metrics["tool_correct"].critical is True
        assert all(case.score_errors == {} for case in artifact.cases)
    python_scores = [
        {name: score for name, score in case.scores.items() if name != "latency"}
        for case in artifacts["python"].cases
    ]
    shell_scores = [
        {name: score for name, score in case.scores.items() if name != "latency"}
        for case in artifacts["shell"].cases
    ]
    assert python_scores == shell_scores
