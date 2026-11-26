"""`magistrate run`, on suites written to `tmp_path` with shell agents."""

import json
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from magistrate import cli_run
from magistrate.cli import app
from magistrate_contracts import RunArtifact
from tests.datasets.helpers import write, write_jsonl
from tests.test_cli import plain

runner = CliRunner()

AGENT = """
import json, os, sys
request = json.load(sys.stdin)
case_id = request["case"]["id"]
if case_id == "broken":
    print("Traceback: the agent crashed", file=sys.stderr)
    sys.exit(1)
error = {"type": "gave_up", "message": "no answer"} if case_id == "gives-up" else None
print(json.dumps({
    "output": {"echo": request["case"]["input"], "auth": os.environ.get("AGENT_AUTH")},
    "usage": {"cost_usd": 0.25},
    "error": error,
}))
"""


def suite(
    root: Path,
    case_ids: list[str],
    *,
    run: str = "{retries: 1}",
    env: str = "{}",
    extra: str = "",
    metrics: str = "[{name: exact, kind: builtin.exact_match}]",
) -> Path:
    write(root / "agent.py", AGENT)
    write_jsonl(
        root / "cases.jsonl", [{"id": case_id, "input": {"q": case_id}} for case_id in case_ids]
    )
    return write(
        root / "magistrate.yaml",
        "suite: demo\n"
        f"target: {{kind: shell, command: [{json.dumps(sys.executable)}, agent.py], env: {env}}}\n"
        "dataset: {path: cases.jsonl}\n"
        f"run: {run}\n"
        f"metrics: {metrics}\n" + extra,
    )


def test_completed_run_writes_a_valid_run_json(tmp_path: Path) -> None:
    config = suite(tmp_path / "suite", ["a", "b", "c"])
    out = tmp_path / "out" / "run.json"

    result = runner.invoke(app, ["run", "--config", str(config), "--out", str(out)])

    assert result.exit_code == 0, result.output
    artifact = RunArtifact.model_validate_json(out.read_text(encoding="utf-8"))
    assert [case.case_id for case in artifact.cases] == ["a", "b", "c"]
    output = plain(result.stdout)
    assert f"run_id        {artifact.run_id}" in output
    assert "results       3" in output
    assert "infra errors  0" in output
    assert not list(out.parent.glob(".*.tmp"))


def test_json_summary(tmp_path: Path) -> None:
    config = suite(tmp_path, ["a", "gives-up"])
    out = tmp_path / "run.json"

    result = runner.invoke(app, ["run", "-c", str(config), "-o", str(out), "--json"])

    assert result.exit_code == 0, result.output
    summary = json.loads(result.stdout)
    artifact = RunArtifact.model_validate_json(out.read_text(encoding="utf-8"))
    assert summary == {
        "run_id": artifact.run_id,
        "run_path": str(out),
        "results": 2,
        "infra_errors": 0,
        "agent_errors": 1,
        "cost_usd": 0.5,
        "duration_s": summary["duration_s"],
        "metrics": {"exact": {"mean": None, "n": 0, "score_errors": 0}},
    }


def test_failed_cases_still_write_run_json(tmp_path: Path) -> None:
    config = suite(tmp_path, ["a", "broken"])
    out = tmp_path / "run.json"

    result = runner.invoke(app, ["run", "-c", str(config), "-o", str(out), "--json"])

    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["infra_errors"] == 1
    artifact = RunArtifact.model_validate_json(out.read_text(encoding="utf-8"))
    broken = next(case for case in artifact.cases if case.case_id == "broken")
    assert broken.infra_error is not None
    assert broken.infra_error.attempts == 2
    # The stderr of the target is shown for each failed attempt, and kept out of run.json.
    stderr = plain(result.stderr)
    assert "[broken] repetition 0, attempt 1/2: infra_failure" in stderr
    assert "attempt 2/2" in stderr
    assert "| Traceback: the agent crashed" in stderr
    assert "the agent crashed" not in out.read_text(encoding="utf-8")


def test_default_out_is_under_the_runs_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = suite(tmp_path / "suite", ["a"])
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(app, ["run", "-c", str(config), "--json"])

    assert result.exit_code == 0, result.output
    summary = json.loads(result.stdout)
    assert summary["run_path"] == f".magistrate/runs/{summary['run_id']}/run.json"
    assert (tmp_path / summary["run_path"]).is_file()


def test_unavailable_target_fails_before_any_case(tmp_path: Path) -> None:
    write_jsonl(tmp_path / "cases.jsonl", [{"id": "a", "input": {}}])
    config = write(
        tmp_path / "magistrate.yaml",
        "suite: demo\n"
        "target: {kind: python, entrypoint: 'simple_agent.nao_existe:run'}\n"
        "dataset: {path: cases.jsonl}\n"
        "metrics: [{name: exact, kind: builtin.exact_match}]\n",
    )
    out = tmp_path / "run.json"

    result = runner.invoke(app, ["run", "-c", str(config), "-o", str(out)])

    assert result.exit_code == 1
    assert "simple_agent.nao_existe:run" in plain(result.stderr)
    assert not out.exists()


def test_existing_out_is_refused_before_running(tmp_path: Path) -> None:
    config = suite(tmp_path, ["a"])
    out = write(tmp_path / "run.json", "keep me\n")

    result = runner.invoke(app, ["run", "-c", str(config), "-o", str(out)])

    assert result.exit_code == 1
    assert "already exists" in plain(result.stderr)
    assert out.read_text(encoding="utf-8") == "keep me\n"


def test_declared_budget_is_warned_about(tmp_path: Path) -> None:
    config = suite(tmp_path, ["a"], run="{max_cost_usd: 5}")

    result = runner.invoke(app, ["run", "-c", str(config), "-o", str(tmp_path / "run.json")])

    assert result.exit_code == 0, result.output
    assert "max_cost_usd is not enforced yet" in plain(result.stderr)


def test_invalid_dataset_exits_with_one(tmp_path: Path) -> None:
    config = suite(tmp_path, ["a"])
    write(tmp_path / "cases.jsonl", '{"id": "a", "input": {}}\n{"id": "a", "input": {}}\n')

    result = runner.invoke(app, ["run", "-c", str(config), "-o", str(tmp_path / "run.json")])

    assert result.exit_code == 1
    stderr = plain(result.stderr)
    assert "error: 1 problem found" in stderr
    assert "[a]" in stderr


def test_missing_variable_exits_with_one_without_values(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("AGENT_TOKEN", raising=False)
    config = suite(tmp_path, ["a"], env='{AGENT_AUTH: "Bearer ${AGENT_TOKEN}"}')

    result = runner.invoke(app, ["run", "-c", str(config), "-o", str(tmp_path / "run.json")])

    assert result.exit_code == 1
    assert "target.env.AGENT_AUTH: environment variable AGENT_TOKEN is not set" in plain(
        result.stderr
    )


def test_secret_never_reaches_the_output_or_run_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AGENT_TOKEN", "s3cr3t-value")
    config = suite(tmp_path, ["broken"], env='{AGENT_AUTH: "Bearer ${AGENT_TOKEN}"}')
    out = tmp_path / "run.json"

    result = runner.invoke(app, ["run", "-c", str(config), "-o", str(out)])

    assert result.exit_code == 0, result.output
    assert "s3cr3t-value" not in result.stdout
    assert "s3cr3t-value" not in result.stderr
    assert "s3cr3t-value" not in out.read_text(encoding="utf-8")


def test_the_agent_sees_the_resolved_secret(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AGENT_TOKEN", "s3cr3t-value")
    config = suite(tmp_path, ["a"], env='{AGENT_AUTH: "Bearer ${AGENT_TOKEN}"}')
    out = tmp_path / "run.json"

    result = runner.invoke(app, ["run", "-c", str(config), "-o", str(out)])

    assert result.exit_code == 0, result.output
    # The agent echoes it in its own output: that is the target's business, not the runner's.
    artifact = RunArtifact.model_validate_json(out.read_text(encoding="utf-8"))
    outcome = artifact.cases[0].outcome
    assert outcome is not None
    assert isinstance(outcome.output, dict)
    assert outcome.output["auth"] == "Bearer s3cr3t-value"


def test_interruption_exits_with_130_and_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = suite(tmp_path, ["a"])
    out = tmp_path / "run.json"

    def interrupted(suite: object) -> RunArtifact:
        raise KeyboardInterrupt

    monkeypatch.setattr(cli_run, "_execute", interrupted)

    result = runner.invoke(app, ["run", "-c", str(config), "-o", str(out)])

    assert result.exit_code == 130
    assert "no run.json written" in plain(result.stderr)
    assert not out.exists()


METRICS = (
    "[{name: no_error, kind: builtin.no_error},"
    " {name: cost, kind: builtin.cost},"
    " {name: echoed, kind: builtin.contains, output_path: echo.q, value: a}]"
)


def test_completed_run_shows_the_mean_of_each_metric(tmp_path: Path) -> None:
    config = suite(tmp_path, ["a", "ab", "gives-up", "b"], metrics=METRICS)
    out = tmp_path / "run.json"

    result = runner.invoke(app, ["run", "-c", str(config), "-o", str(out)])

    assert result.exit_code == 0, result.output
    artifact = RunArtifact.model_validate_json(out.read_text(encoding="utf-8"))
    assert all(set(case.scores) == {"no_error", "cost", "echoed"} for case in artifact.cases)
    lines = plain(result.stdout).splitlines()
    header = next(i for i, line in enumerate(lines) if line.startswith("metric"))
    assert lines[header].split() == ["metric", "mean", "n", "score", "errors"]
    rows = {line.split()[0]: line.split()[1:] for line in lines[header + 1 :]}
    assert rows == {
        "no_error": ["0.7500", "4", "0"],
        "cost": ["0.2500", "4", "0"],
        "echoed": ["0.5000", "4", "0"],
    }


def test_json_summary_has_the_metrics(tmp_path: Path) -> None:
    config = suite(tmp_path, ["a", "gives-up"], metrics=METRICS)
    out = tmp_path / "run.json"

    result = runner.invoke(app, ["run", "-c", str(config), "-o", str(out), "--json"])

    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["metrics"] == {
        "no_error": {"mean": 0.5, "n": 2, "score_errors": 0},
        "cost": {"mean": 0.25, "n": 2, "score_errors": 0},
        "echoed": {"mean": 0.5, "n": 2, "score_errors": 0},
    }


def test_invalid_metric_fails_before_any_case(tmp_path: Path) -> None:
    config = suite(
        tmp_path,
        ["a"],
        metrics=(
            "[{name: protocol, kind: builtin.regex, pattern: '([a-z]'},"
            " {name: s, kind: builtin.field}]"
        ),
    )
    write(tmp_path / "agent.py", "raise SystemExit('the target must never run')\n")
    out = tmp_path / "run.json"

    result = runner.invoke(app, ["run", "-c", str(config), "-o", str(out)])

    assert result.exit_code == 1
    stderr = plain(result.stderr)
    assert "error: 2 metric problems found" in stderr
    assert "metrics[0].pattern: metric 'protocol': invalid regular expression" in stderr
    assert "metrics[1].field: metric 's': missing required parameter" in stderr
    assert not out.exists()


def test_scoring_errors_are_warned_about(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from tests.metrics.helpers import entry_point

    plugin = entry_point("acme.picky", "tests.metrics.plugins:picky", "acme-metrics")
    monkeypatch.setattr("magistrate.metrics.registry._default_entry_points", lambda: [plugin])
    config = suite(tmp_path, ["a", "b", "c"], metrics="[{name: picky, kind: acme.picky}]")
    out = tmp_path / "run.json"

    result = runner.invoke(app, ["run", "-c", str(config), "-o", str(out), "--json"])

    assert result.exit_code == 0, result.output
    assert "warning: metric picky: 3 pairs failed to score; first: KeyError: 'text'" in plain(
        result.stderr
    )
    assert json.loads(result.stdout)["metrics"]["picky"] == {
        "mean": None,
        "n": 0,
        "score_errors": 3,
    }
    artifact = RunArtifact.model_validate_json(out.read_text(encoding="utf-8"))
    assert all(case.score_errors["picky"].startswith("KeyError") for case in artifact.cases)
