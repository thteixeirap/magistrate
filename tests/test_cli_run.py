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
        "mode": "live",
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

    def interrupted(suite: object, judge_mode: object = None, mode: object = None) -> RunArtifact:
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


# ---------------------------------------------------------------- --judge-mode (llm-judge D14)

JUDGE_METRICS = (
    "[{name: exact, kind: builtin.exact_match},"
    " {name: quality, kind: builtin.judge, rubric: rubric.yaml, recordings: rec.jsonl,"
    " judge: {provider: anthropic, model: claude-sonnet-5-5, mode: live}}]"
)


def judge_suite(root: Path) -> Path:
    config = suite(root, ["a", "b"], metrics=JUDGE_METRICS)
    write(root / "rubric.yaml", "criteria: Is it an echo?\nscale: {min: 1, max: 5}\n")
    return config


def test_live_config_run_in_fake(tmp_path: Path) -> None:
    config = judge_suite(tmp_path)
    plain_out, fake_out = tmp_path / "a.json", tmp_path / "b.json"

    result = runner.invoke(
        app, ["run", "-c", str(config), "-o", str(fake_out), "--judge-mode", "fake", "--json"]
    )

    assert result.exit_code == 0, result.output
    summary = json.loads(result.stdout)
    assert summary["metrics"]["quality"]["judge_mode"] == "fake"
    assert "judge_mode" not in summary["metrics"]["exact"]
    artifact = RunArtifact.model_validate_json(fake_out.read_text(encoding="utf-8"))
    judge = artifact.metrics["quality"].judge
    assert judge is not None
    assert judge.mode == "fake"
    assert all(case.scores["quality"] is not None for case in artifact.cases)
    # Same config, other mode: the config_hash is the one of the file as written.
    replayed = runner.invoke(
        app, ["run", "-c", str(config), "-o", str(plain_out), "--judge-mode", "replay"]
    )
    assert replayed.exit_code == 1  # no recordings yet: refused before the first case
    assert "rec.jsonl not found" in replayed.output


def test_judge_mode_keeps_the_config_hash(tmp_path: Path) -> None:
    config = judge_suite(tmp_path)
    write(tmp_path / "rec.jsonl", "")
    outs = [tmp_path / "fake.json", tmp_path / "replay.json"]

    for mode, out in zip(["fake", "replay"], outs, strict=True):
        result = runner.invoke(
            app, ["run", "-c", str(config), "-o", str(out), "--judge-mode", mode]
        )
        assert result.exit_code == 0, result.output

    fake, replay = (
        RunArtifact.model_validate_json(out.read_text(encoding="utf-8")) for out in outs
    )
    assert fake.config_hash == replay.config_hash
    assert replay.cases[0].score_errors["quality"].startswith("ReplayMiss")


def test_live_without_key_is_refused(tmp_path: Path) -> None:
    config = judge_suite(tmp_path)

    result = runner.invoke(app, ["run", "-c", str(config), "-o", str(tmp_path / "r.json")])

    assert result.exit_code == 1
    assert "ANTHROPIC_API_KEY is not set" in plain(result.output)
    assert not (tmp_path / "r.json").exists()


def test_judge_column_in_the_summary(tmp_path: Path) -> None:
    config = judge_suite(tmp_path)

    result = runner.invoke(
        app, ["run", "-c", str(config), "-o", str(tmp_path / "r.json"), "--judge-mode", "fake"]
    )

    assert result.exit_code == 0, result.output
    lines = plain(result.stdout).splitlines()
    assert any(line.split()[-1] == "judge" for line in lines if line.startswith("metric"))
    assert any(line.startswith("quality") and line.endswith("fake") for line in lines)
    assert any(line.startswith("exact") and line.endswith("-") for line in lines)


def test_invalid_judge_mode_is_a_usage_error(tmp_path: Path) -> None:
    config = judge_suite(tmp_path)

    result = runner.invoke(app, ["run", "-c", str(config), "--judge-mode", "record"])

    assert result.exit_code == 2
    assert "live" in plain(result.output)
    assert "replay" in plain(result.output)


def test_judge_mode_without_judge_metrics(tmp_path: Path) -> None:
    config = suite(tmp_path, ["a"])

    result = runner.invoke(
        app, ["run", "-c", str(config), "-o", str(tmp_path / "r.json"), "--judge-mode", "fake"]
    )

    assert result.exit_code == 0, result.output
    assert "judge" not in plain(result.stdout).split("metric", 1)[1]


def test_run_json_is_read_only_and_holds_no_secret(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AGENT_TOKEN", "s3cr3t-value")
    config = suite(tmp_path, ["a"], env='{AGENT_AUTH: "Bearer ${AGENT_TOKEN}"}')
    # An agent that does not echo the secret: whatever else reaches run.json comes from Magistrate.
    write(
        tmp_path / "agent.py",
        'import json, sys\njson.load(sys.stdin)\nprint(json.dumps({"output": "ok"}))\n',
    )
    out = tmp_path / "run.json"

    result = runner.invoke(app, ["run", "-c", str(config), "-o", str(out)])

    assert result.exit_code == 0, result.output
    assert "s3cr3t-value" not in out.read_text(encoding="utf-8")
    assert out.stat().st_mode & 0o777 == 0o444


def test_git_options_are_recorded_outside_the_config_hash(tmp_path: Path) -> None:
    config = suite(tmp_path / "suite", ["a"])
    plain_out, git_out = tmp_path / "plain.json", tmp_path / "git.json"

    runner.invoke(app, ["run", "-c", str(config), "--out", str(plain_out)])
    git_args = ["--commit", "abc123", "--branch", "feat/x", "--pr", "7"]
    result = runner.invoke(app, ["run", "-c", str(config), "--out", str(git_out), *git_args])

    assert result.exit_code == 0, result.output
    without = RunArtifact.model_validate_json(plain_out.read_text(encoding="utf-8"))
    with_git = RunArtifact.model_validate_json(git_out.read_text(encoding="utf-8"))
    assert without.git is None
    assert json.loads(plain_out.read_text(encoding="utf-8"))["git"] is None
    assert with_git.git is not None
    assert (with_git.git.commit, with_git.git.branch, with_git.git.pr) == ("abc123", "feat/x", 7)
    assert with_git.config_hash == without.config_hash


def test_empty_git_options_count_as_absent(tmp_path: Path) -> None:
    config = suite(tmp_path / "suite", ["a"])
    out = tmp_path / "run.json"

    result = runner.invoke(
        app, ["run", "-c", str(config), "--out", str(out), "--commit", "abc", "--branch", ""]
    )

    assert result.exit_code == 0, result.output
    artifact = RunArtifact.model_validate_json(out.read_text(encoding="utf-8"))
    assert artifact.git is not None
    assert (artifact.git.commit, artifact.git.branch, artifact.git.pr) == ("abc", None, None)


def test_non_positive_pr_is_a_usage_error(tmp_path: Path) -> None:
    config = suite(tmp_path / "suite", ["a"])

    result = runner.invoke(app, ["run", "-c", str(config), "--pr", "0"])

    assert result.exit_code == 2


# ---------------------------------------------------------------- --mode (RUN-06)


def modes_suite(root: Path, modes: str | None) -> Path:
    config = suite(root, ["a", "b"])
    if modes is not None:
        text = config.read_text(encoding="utf-8").replace(
            "env: {}}", f"env: {{}}, modes: {modes}}}"
        )
        config.write_text(text, encoding="utf-8")
    return config


def test_declared_mode_is_used_and_keeps_the_config_hash(tmp_path: Path) -> None:
    config = modes_suite(tmp_path, "[live, replay]")
    plain_out, replay_out = tmp_path / "plain.json", tmp_path / "replay.json"

    assert runner.invoke(app, ["run", "-c", str(config), "-o", str(plain_out)]).exit_code == 0
    result = runner.invoke(
        app, ["run", "-c", str(config), "-o", str(replay_out), "--mode", "replay", "--json"]
    )

    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["mode"] == "replay"
    replay = RunArtifact.model_validate_json(replay_out.read_text(encoding="utf-8"))
    original = RunArtifact.model_validate_json(plain_out.read_text(encoding="utf-8"))
    assert replay.mode == "replay"
    assert original.mode == "live"
    assert replay.config_hash == original.config_hash
    assert "does not declare" not in plain(result.stderr)


def test_undeclared_mode_falls_back_to_live_with_a_warning(tmp_path: Path) -> None:
    config = modes_suite(tmp_path, None)
    out = tmp_path / "run.json"

    result = runner.invoke(app, ["run", "-c", str(config), "-o", str(out), "--mode", "hybrid"])

    assert result.exit_code == 0, result.output
    assert "does not declare mode hybrid" in plain(result.stderr)
    assert "the run goes live" in plain(result.stderr)
    assert "mode          live" in plain(result.stdout)
    assert RunArtifact.model_validate_json(out.read_text(encoding="utf-8")).mode == "live"


def test_invalid_mode_is_a_usage_error(tmp_path: Path) -> None:
    config = modes_suite(tmp_path, None)

    result = runner.invoke(app, ["run", "-c", str(config), "--mode", "record"])

    assert result.exit_code == 2
    assert "hybrid" in plain(result.output)
