"""`magistrate run`, on suites written to `tmp_path` with shell agents."""

import json
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner, Result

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
        "cached": 0,
        "cost_usd": 0.5,
        "spent_usd": 0.5,
        "estimated_cost_usd": None,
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


def test_declared_budget_is_enforced_without_a_warning(tmp_path: Path) -> None:
    config = suite(tmp_path, ["a"], run="{max_cost_usd: 5}")

    result = runner.invoke(app, ["run", "-c", str(config), "-o", str(tmp_path / "run.json")])

    assert result.exit_code == 0, result.output
    assert "not enforced" not in plain(result.stderr)
    assert "could not be enforced" not in plain(result.stderr)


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

    def interrupted(*args: object, **kwargs: object) -> RunArtifact:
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

    result = runner.invoke(app, ["run", "-c", str(config), "-o", str(out), "--mode", "replay"])

    assert result.exit_code == 0, result.output
    assert "does not declare mode replay" in plain(result.stderr)
    assert "the run goes live" in plain(result.stderr)
    assert "mode          live" in plain(result.stdout)
    assert RunArtifact.model_validate_json(out.read_text(encoding="utf-8")).mode == "live"


def test_invalid_mode_is_a_usage_error(tmp_path: Path) -> None:
    config = modes_suite(tmp_path, None)

    result = runner.invoke(app, ["run", "-c", str(config), "--mode", "record"])

    assert result.exit_code == 2
    assert "hybrid" in plain(result.output)


# ---------------------------------------------------------------- --baseline (RUN-11)

TRACED_AGENT = """
import json, sys
request = json.load(sys.stdin)
baseline = request.get("baseline_trace_ref")
print(json.dumps({
    "output": {"mode": request["mode"], "baseline": baseline["id"] if baseline else None},
    "trace_ref": {"system": "demo", "id": request["run_id"] + "/" + request["case"]["id"]},
}))
"""


def traced_suite(root: Path, case_ids: list[str], *, target_extra: str = "") -> Path:
    write(root / "agent.py", TRACED_AGENT)
    write_jsonl(root / "cases.jsonl", [{"id": c, "input": {"q": c}} for c in case_ids])
    return write(
        root / "magistrate.yaml",
        "suite: demo\n"
        f"target: {{kind: shell, command: [{json.dumps(sys.executable)}, agent.py]"
        f"{target_extra}}}\n"
        "dataset: {path: cases.jsonl}\n"
        "metrics: [{name: no_error, kind: builtin.no_error}]\n",
    )


def run_traced(config: Path, out: Path, *args: str) -> Result:
    return runner.invoke(app, ["run", "-c", str(config), "-o", str(out), "--json", *args])


def test_head_run_reuses_the_baseline(tmp_path: Path) -> None:
    config = traced_suite(tmp_path, ["a", "b"], target_extra=", modes: [hybrid]")
    base_out, head_out = tmp_path / "base.json", tmp_path / "head.json"
    base = run_traced(config, base_out)
    head = run_traced(config, head_out, "--baseline", str(base_out))

    assert base.exit_code == 0, base.output
    assert head.exit_code == 0, head.output
    base_run = RunArtifact.model_validate_json(base_out.read_text(encoding="utf-8"))
    head_run = RunArtifact.model_validate_json(head_out.read_text(encoding="utf-8"))
    assert base_run.mode == "live"
    assert head_run.mode == "hybrid"
    assert head_run.baseline_run_id == base_run.run_id
    summary = json.loads(head.stdout)
    assert summary["baseline_run_id"] == base_run.run_id
    assert summary["baseline_traces"] == 2
    outputs = {c.case_id: c.outcome.output for c in head_run.cases if c.outcome}
    assert outputs["a"] == {"mode": "hybrid", "baseline": f"{base_run.run_id}/a"}


def test_baseline_by_run_id_and_summary_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    config = traced_suite(tmp_path, ["a"], target_extra=", modes: [hybrid]")
    base = json.loads(runner.invoke(app, ["run", "-c", str(config), "--json"]).stdout)

    result = runner.invoke(app, ["run", "-c", str(config), "--baseline", base["run_id"]])

    assert result.exit_code == 0, result.output
    assert f"baseline      {base['run_id']} (1 of 1 pairs with trace)" in plain(result.stdout)


def test_baseline_is_ignored_when_the_target_has_no_hybrid(tmp_path: Path) -> None:
    config = traced_suite(tmp_path, ["a"])
    base_out, head_out = tmp_path / "base.json", tmp_path / "head.json"
    run_traced(config, base_out)

    head = run_traced(config, head_out, "--baseline", str(base_out))

    assert head.exit_code == 0
    stderr = plain(head.stderr)
    assert "baseline is ignored and the run stays in mode live" in stderr
    head_run = RunArtifact.model_validate_json(head_out.read_text(encoding="utf-8"))
    assert head_run.mode == "live"
    assert head_run.baseline_run_id is None
    assert "baseline_run_id" not in json.loads(head.stdout)


def test_baseline_with_another_mode_is_a_usage_error(tmp_path: Path) -> None:
    config = traced_suite(tmp_path, ["a"], target_extra=", modes: [hybrid, replay]")
    base_out = tmp_path / "base.json"
    run_traced(config, base_out)

    result = run_traced(
        config, tmp_path / "head.json", "--baseline", str(base_out), "--mode", "replay"
    )

    assert result.exit_code == 2
    assert not (tmp_path / "head.json").exists()


def test_missing_baseline_is_an_error(tmp_path: Path) -> None:
    config = traced_suite(tmp_path, ["a"], target_extra=", modes: [hybrid]")
    out = tmp_path / "head.json"

    result = run_traced(config, out, "--baseline", "01ZZZZZZZZZZZZZZZZZZZZZZZZ")

    assert result.exit_code == 1
    assert "cannot use the baseline" in plain(result.stderr)
    assert not out.exists()


def test_baseline_of_another_suite_is_an_error(tmp_path: Path) -> None:
    config = traced_suite(tmp_path / "one", ["a"], target_extra=", modes: [hybrid]")
    other = traced_suite(tmp_path / "two", ["a"], target_extra=", modes: [hybrid]")
    other.write_text(other.read_text(encoding="utf-8").replace("suite: demo", "suite: other"))
    other_out = tmp_path / "other.json"
    run_traced(other, other_out)

    result = run_traced(config, tmp_path / "head.json", "--baseline", str(other_out))

    assert result.exit_code == 1
    assert "'other'" in plain(result.stderr)


def test_hybrid_without_baseline_goes_live(tmp_path: Path) -> None:
    config = traced_suite(tmp_path, ["a"], target_extra=", modes: [hybrid]")
    out = tmp_path / "run.json"

    result = run_traced(config, out, "--mode", "hybrid")

    assert result.exit_code == 0
    assert "mode hybrid needs --baseline" in plain(result.stderr)
    assert RunArtifact.model_validate_json(out.read_text(encoding="utf-8")).mode == "live"


def test_hybrid_target_mode_without_baseline_warns(tmp_path: Path) -> None:
    """Review: target.mode hybrid with no --baseline goes live, and says so."""
    config = traced_suite(tmp_path, ["a"], target_extra=", mode: hybrid")
    out = tmp_path / "run.json"

    result = run_traced(config, out)

    assert result.exit_code == 0, result.output
    assert "target.mode is hybrid, but hybrid needs --baseline" in plain(result.stderr)
    assert RunArtifact.model_validate_json(out.read_text(encoding="utf-8")).mode == "live"


def test_ignored_baseline_of_another_suite_is_not_an_error(tmp_path: Path) -> None:
    """Review: the Action passes --baseline to targets without hybrid; a renamed suite must
    not break their head run."""
    config = traced_suite(tmp_path / "one", ["a"])
    other = traced_suite(tmp_path / "two", ["a"])
    other.write_text(other.read_text(encoding="utf-8").replace("suite: demo", "suite: other"))
    other_out = tmp_path / "other.json"
    run_traced(other, other_out)

    result = run_traced(config, tmp_path / "head.json", "--baseline", str(other_out))

    assert result.exit_code == 0, result.output
    assert "baseline is ignored" in plain(result.stderr)


# ---------------------------------------------------------------- cache, budget, resume


def invoke(config: Path, out: Path, *args: str) -> Result:
    return runner.invoke(app, ["run", "-c", str(config), "-o", str(out), "--json", *args])


def journals() -> list[Path]:
    return list(cli_run.JOURNAL_RUNS_DIR.rglob("journal.jsonl"))


def test_cache_without_a_version_is_a_usage_error(tmp_path: Path) -> None:
    config = suite(tmp_path, ["a"])

    for args in (["--cache"], ["--cache-dir", str(tmp_path / "c")]):
        result = invoke(config, tmp_path / "run.json", *args)

        assert result.exit_code == 2
        assert "--target-version" in plain(result.stderr)
    assert not (tmp_path / "run.json").exists()


def test_second_cached_run_does_not_call_the_target(tmp_path: Path) -> None:
    config = suite(tmp_path / "suite", ["a", "b"])
    cache = tmp_path / "cache"
    args = ["--cache-dir", str(cache), "--target-version", "v1"]

    first = invoke(config, tmp_path / "first.json", *args)
    second = invoke(config, tmp_path / "second.json", *args)

    assert first.exit_code == 0, first.output
    assert second.exit_code == 0, second.output
    assert json.loads(first.stdout)["cached"] == 0
    summary = json.loads(second.stdout)
    assert summary["cached"] == 2
    assert summary["spent_usd"] == 0
    assert summary["cost_usd"] == 0.5
    artifact = RunArtifact.model_validate_json((tmp_path / "second.json").read_text("utf-8"))
    assert artifact.target_version == "v1"
    assert all(case.cached for case in artifact.cases)
    assert list(cache.rglob("*.json"))


def test_target_version_alone_is_only_recorded(tmp_path: Path) -> None:
    config = suite(tmp_path, ["a"])

    result = invoke(config, tmp_path / "run.json", "--target-version", "abc")

    assert result.exit_code == 0, result.output
    artifact = RunArtifact.model_validate_json((tmp_path / "run.json").read_text("utf-8"))
    assert artifact.target_version == "abc"


def test_the_journal_is_gone_after_a_completed_run(tmp_path: Path) -> None:
    config = suite(tmp_path, ["a", "b"])

    result = invoke(config, tmp_path / "run.json")

    assert result.exit_code == 0, result.output
    assert journals() == []


def test_budget_exceeded_exits_with_4_and_the_run_is_resumed(tmp_path: Path) -> None:
    config = suite(tmp_path / "suite", ["a", "b", "c", "d"], run="{concurrency: 1}")
    out = tmp_path / "run.json"

    stopped = invoke(config, out, "--max-cost-usd", "0.4")

    assert stopped.exit_code == 4, stopped.output
    assert not out.exists()
    error = plain(stopped.stderr)
    assert "cost budget exceeded" in error
    assert "0.5000" in error
    assert "0.4000" in error
    [journal] = journals()
    run_id = journal.parent.name
    assert f"--resume {run_id}" in error
    assert "the budget is per invocation: a resume starts with a fresh one" in error

    resumed = invoke(config, out, "--resume", run_id)

    assert resumed.exit_code == 0, resumed.output
    summary = json.loads(resumed.stdout)
    assert summary["run_id"] == run_id
    assert summary["results"] == 4
    assert summary["spent_usd"] == 0.5  # only the two pairs that were missing
    assert journals() == []


def test_the_lower_of_config_and_flag_applies(tmp_path: Path) -> None:
    config = suite(tmp_path, ["a", "b", "c"], run="{concurrency: 1, max_cost_usd: 0.3}")

    result = invoke(config, tmp_path / "run.json", "--max-cost-usd", "5")

    assert result.exit_code == 4
    assert "0.3000" in plain(result.stderr)


def test_non_positive_max_cost_is_a_usage_error(tmp_path: Path) -> None:
    config = suite(tmp_path, ["a"])

    result = invoke(config, tmp_path / "run.json", "--max-cost-usd", "0")

    assert result.exit_code == 2


def test_estimate_from_the_baseline_warns_when_over_the_limit(tmp_path: Path) -> None:
    config = suite(tmp_path / "suite", ["a", "b", "c", "d"], run="{concurrency: 1}")
    base = invoke(config, tmp_path / "base.json")
    assert base.exit_code == 0, base.output

    head = invoke(
        config, tmp_path / "head.json", "--baseline", str(tmp_path / "base.json"),
        "--max-cost-usd", "2",
    )  # fmt: skip
    over = invoke(
        config, tmp_path / "over.json", "--baseline", str(tmp_path / "base.json"),
        "--max-cost-usd", "0.5",
    )  # fmt: skip

    assert head.exit_code == 0, head.output
    assert "estimated cost: 1.0000 USD" in plain(head.stderr)
    assert "over the limit" not in plain(head.stderr)
    assert json.loads(head.stdout)["estimated_cost_usd"] == 1.0
    assert "over the limit" in plain(over.stderr)


def test_limit_without_a_reference_says_there_is_no_estimate(tmp_path: Path) -> None:
    config = suite(tmp_path, ["a"])

    result = invoke(config, tmp_path / "run.json", "--max-cost-usd", "5")

    assert "estimated cost: unknown" in plain(result.stderr)
    assert json.loads(result.stdout)["estimated_cost_usd"] is None


def test_target_without_cost_warns_that_the_budget_was_not_enforced(tmp_path: Path) -> None:
    config = traced_suite(tmp_path, ["a", "b"])

    result = run_traced(config, tmp_path / "run.json", "--max-cost-usd", "1")

    assert result.exit_code == 0, result.output
    assert "could not be enforced" in plain(result.stderr)


def test_resume_without_a_journal_is_an_error(tmp_path: Path) -> None:
    config = suite(tmp_path, ["a"])

    result = invoke(config, tmp_path / "run.json", "--resume", "01JDX3M4Q8Z5K7N2P9R6T0VWYB")

    assert result.exit_code == 1
    assert "no journal found" in plain(result.stderr)
    assert not (tmp_path / "run.json").exists()


def test_resume_of_another_target_version_is_an_error(tmp_path: Path) -> None:
    config = suite(tmp_path / "suite", ["a", "b", "c"], run="{concurrency: 1}")
    stopped = invoke(config, tmp_path / "run.json", "--max-cost-usd", "0.3")
    [journal] = journals()

    result = invoke(
        config, tmp_path / "run.json", "--resume", journal.parent.name, "--target-version", "v9"
    )

    assert stopped.exit_code == 4
    assert result.exit_code == 1
    assert "target_version" in plain(result.stderr)
