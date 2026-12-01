"""`action/run.sh` end to end (spec github-action), on a temporary git repository.

The repository holds a copy of `examples/simple-agent`; the base commit has the agent as is, and
each test writes its own head. Nothing reaches the network: the comment step runs without a
token, which also checks that a failed comment never changes the gate's result.
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from magistrate_contracts import RunArtifact

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "action" / "run.sh"
EXAMPLE = REPO_ROOT / "examples" / "simple-agent"
CONFIG = "agent/magistrate.shell.yaml"
BIN = Path(sys.executable).parent

GIT = shutil.which("git")
BASH = shutil.which("bash")
pytestmark = pytest.mark.skipif(GIT is None or BASH is None, reason="needs git and bash")


def git(repo: Path, *args: str) -> str:
    assert GIT is not None
    return subprocess.run(  # noqa: S603 - fixed, trusted arguments
        [GIT, "-C", str(repo), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


def commit(repo: Path, message: str) -> str:
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", message)
    return git(repo, "rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name, value in {
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.com",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.com",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
    }.items():
        monkeypatch.setenv(name, value)
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    return root


def add_agent(repo: Path) -> None:
    shutil.copytree(EXAMPLE, repo / "agent", ignore=shutil.ignore_patterns("__pycache__"))


def break_refunds(repo: Path) -> None:
    """The head regression: refund requests are no longer routed to `create_refund`."""
    logic = repo / "agent" / "simple_agent" / "logic.py"
    text = logic.read_text(encoding="utf-8")
    broken = text.replace('("create_refund", ("reembolso"', '("talk_to_human", ("reembolso"')
    assert broken != text
    logic.write_text(broken, encoding="utf-8")


def run_action(
    repo: Path, tmp_path: Path, interpreter: str | None = None, **inputs: str
) -> tuple[subprocess.CompletedProcess[str], dict[str, str], Path]:
    out = tmp_path / "out"
    github_output = tmp_path / "github_output"
    summary = tmp_path / "summary.md"
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("GITHUB_", "MAGISTRATE_", "SIMPLE_AGENT_"))
    }
    env |= {
        "PATH": f"{BIN}{os.pathsep}{env.get('PATH', '')}",
        "MAGISTRATE_BIN": str(BIN / "magistrate"),
        "MAGISTRATE_CONFIG": CONFIG,
        "MAGISTRATE_OUT_DIR": str(out),
        "MAGISTRATE_BASE_REF": "main",
        "MAGISTRATE_HEAD_REF": "feat/x",
        "MAGISTRATE_PR": "7",
        "MAGISTRATE_COMMENT": "false",
        "GITHUB_OUTPUT": str(github_output),
        "GITHUB_STEP_SUMMARY": str(summary),
    }
    env |= inputs
    shell = interpreter or BASH
    assert shell is not None
    result = subprocess.run(  # noqa: S603 - fixed, trusted arguments
        [shell, str(SCRIPT)], cwd=repo, env=env, capture_output=True, text=True, timeout=300
    )
    outputs: dict[str, str] = {}
    if github_output.exists():
        for line in github_output.read_text(encoding="utf-8").splitlines():
            key, _, value = line.partition("=")
            outputs[key] = value
    return result, outputs, out


def load(path: Path) -> RunArtifact:
    return RunArtifact.model_validate_json(path.read_text(encoding="utf-8"))


def test_pr_without_regression_passes(repo: Path, tmp_path: Path) -> None:
    add_agent(repo)
    base = commit(repo, "base")
    (repo / "agent" / "NOTES.md").write_text("no behaviour change\n", encoding="utf-8")
    head = commit(repo, "head")

    result, outputs, out = run_action(repo, tmp_path, MAGISTRATE_BASE_SHA=base)

    assert result.returncode == 0, result.stderr
    assert outputs["verdict"] == "passed"
    base_run, head_run = load(out / "base" / "run.json"), load(out / "head" / "run.json")
    assert base_run.git is not None
    assert (base_run.git.commit, base_run.git.branch, base_run.git.pr) == (base, "main", None)
    assert head_run.git is not None
    assert (head_run.git.commit, head_run.git.branch, head_run.git.pr) == (head, "feat/x", 7)
    summary = (tmp_path / "summary.md").read_text(encoding="utf-8")
    assert "✅ **Gate passed**" in summary
    assert "tool\\_correct" in summary
    assert f"- git: feat/x {head} PR" in summary  # where the head run came from
    assert Path(outputs["report-html"]).read_text(encoding="utf-8").startswith("<!doctype html>")
    assert json.loads(Path(outputs["comparison"]).read_text())["critical_regressions"] == []
    assert "base-worktree" not in git(repo, "worktree", "list")


def test_critical_regression_fails_the_check(repo: Path, tmp_path: Path) -> None:
    add_agent(repo)
    base = commit(repo, "base")
    break_refunds(repo)
    commit(repo, "regress")

    result, outputs, out = run_action(repo, tmp_path, MAGISTRATE_BASE_SHA=base)

    assert result.returncode == 3, result.stderr
    assert outputs["verdict"] == "regressed"
    comment = Path(outputs["report-md"]).read_text(encoding="utf-8")
    assert "❌ **Gate failed**: critical metric regressed: `tool_correct`." in comment
    data = json.loads((out / "comparison.json").read_text(encoding="utf-8"))
    assert data["critical_regressions"] == ["tool_correct"]


def test_gate_off_reports_but_passes(repo: Path, tmp_path: Path) -> None:
    add_agent(repo)
    base = commit(repo, "base")
    break_refunds(repo)
    commit(repo, "regress")

    result, outputs, _ = run_action(
        repo, tmp_path, MAGISTRATE_BASE_SHA=base, MAGISTRATE_FAIL_ON_REGRESSION="false"
    )

    assert result.returncode == 0, result.stderr
    assert outputs["verdict"] == "regressed"
    assert "(fail-on-regression is off)" in Path(outputs["report-md"]).read_text(encoding="utf-8")


def test_new_suite_has_no_base(repo: Path, tmp_path: Path) -> None:
    (repo / "README.md").write_text("empty\n", encoding="utf-8")
    base = commit(repo, "base without the suite")
    add_agent(repo)
    commit(repo, "add the suite")

    result, outputs, out = run_action(repo, tmp_path, MAGISTRATE_BASE_SHA=base)

    assert result.returncode == 0, result.stderr
    assert outputs["verdict"] == "no-base"
    assert not (out / "base").exists()
    assert not (out / "comparison.json").exists()
    assert "**No base run**" in Path(outputs["report-md"]).read_text(encoding="utf-8")


def test_failed_comment_is_a_warning(repo: Path, tmp_path: Path) -> None:
    add_agent(repo)
    base = commit(repo, "base")
    break_refunds(repo)
    commit(repo, "regress")

    # No GITHUB_TOKEN: the comment fails before any request.
    result, outputs, _ = run_action(
        repo, tmp_path, MAGISTRATE_BASE_SHA=base, MAGISTRATE_COMMENT="true"
    )

    assert result.returncode == 3
    assert outputs["verdict"] == "regressed"
    assert "GITHUB_TOKEN is not set" in result.stderr
    assert "::warning::could not comment on the pull request" in result.stderr


def test_outside_a_pull_request(repo: Path, tmp_path: Path) -> None:
    add_agent(repo)
    commit(repo, "base")

    result, outputs, out = run_action(repo, tmp_path)

    assert result.returncode == 1
    assert "pass base-sha" in result.stderr
    assert outputs == {}
    assert not (out / "base").exists()


def test_broken_head_fails_without_a_comment(repo: Path, tmp_path: Path) -> None:
    add_agent(repo)
    base = commit(repo, "base")
    config = repo / CONFIG
    config.write_text(
        config.read_text(encoding="utf-8").replace("datasets/cases.jsonl", "missing.jsonl"),
        encoding="utf-8",
    )
    commit(repo, "break the config")

    result, outputs, out = run_action(
        repo, tmp_path, MAGISTRATE_BASE_SHA=base, MAGISTRATE_COMMENT="true"
    )

    assert result.returncode == 1
    assert "magistrate run failed on the head commit" in result.stderr
    assert outputs == {}
    assert not (out / "comment.md").exists()


def test_missing_config_in_the_workspace(repo: Path, tmp_path: Path) -> None:
    add_agent(repo)
    base = commit(repo, "base")

    result, _, _ = run_action(
        repo, tmp_path, MAGISTRATE_BASE_SHA=base, MAGISTRATE_CONFIG="nope/magistrate.yaml"
    )

    assert result.returncode == 1
    assert "nope/magistrate.yaml does not exist in the workspace" in result.stderr


@pytest.mark.skipif(not Path("/bin/bash").exists(), reason="needs /bin/bash")
def test_runs_under_the_system_bash_with_empty_options(repo: Path, tmp_path: Path) -> None:
    """macOS's /bin/bash is 3.2: empty arrays (no judge mode, no PR, no base) must not break."""
    (repo / "README.md").write_text("empty\n", encoding="utf-8")
    base = commit(repo, "base without the suite")
    add_agent(repo)
    commit(repo, "add the suite")

    result, outputs, out = run_action(
        repo,
        tmp_path,
        interpreter="/bin/bash",
        MAGISTRATE_BASE_SHA=base,
        MAGISTRATE_PR="",
        MAGISTRATE_HEAD_SHA="0123456789abcdef0123456789abcdef01234567",
    )

    assert result.returncode == 0, result.stderr
    assert outputs["verdict"] == "no-base"
    head_run = load(out / "head" / "run.json")
    assert head_run.git is not None
    assert head_run.git.commit == "0123456789abcdef0123456789abcdef01234567"
    assert head_run.git.pr is None


def test_a_later_failure_keeps_the_regression_verdict(repo: Path, tmp_path: Path) -> None:
    add_agent(repo)
    base = commit(repo, "base")
    break_refunds(repo)
    commit(repo, "regress")

    # An invalid --max-cases makes `magistrate report` fail after the comparison.
    result, outputs, _ = run_action(
        repo, tmp_path, MAGISTRATE_BASE_SHA=base, MAGISTRATE_MAX_CASES="-1"
    )

    assert result.returncode == 1
    assert "magistrate report (md) failed" in result.stderr
    assert outputs["verdict"] == "regressed"


def test_turning_critical_off_in_the_pr_does_not_dodge_the_gate(repo: Path, tmp_path: Path) -> None:
    add_agent(repo)
    base = commit(repo, "base")
    break_refunds(repo)
    config = repo / CONFIG
    text = config.read_text(encoding="utf-8")
    config.write_text(text.replace("critical: true", "critical: false"), encoding="utf-8")
    commit(repo, "regress and hide it")

    result, outputs, _ = run_action(repo, tmp_path, MAGISTRATE_BASE_SHA=base)

    assert result.returncode == 3, result.stderr
    assert outputs["verdict"] == "regressed"


def declare_hybrid(repo: Path) -> None:
    config = repo / CONFIG
    text = config.read_text(encoding="utf-8")
    declared = text.replace(
        'command: ["python", "-m", "simple_agent"]',
        'command: ["python", "-m", "simple_agent"]\n  modes: [hybrid]',
    )
    assert declared != text
    config.write_text(declared, encoding="utf-8")


def test_head_runs_in_hybrid_against_the_base(repo: Path, tmp_path: Path) -> None:
    add_agent(repo)
    declare_hybrid(repo)
    base = commit(repo, "base")
    (repo / "agent" / "NOTES.md").write_text("no behaviour change\n", encoding="utf-8")
    commit(repo, "head")

    result, outputs, out = run_action(repo, tmp_path, MAGISTRATE_BASE_SHA=base)

    assert result.returncode == 0, result.stderr
    base_run, head_run = load(out / "base" / "run.json"), load(out / "head" / "run.json")
    assert base_run.mode == "live"
    assert head_run.mode == "hybrid"
    assert head_run.baseline_run_id == base_run.run_id
    # simple-agent reports no trace_ref: nothing was reused, so the comparison is not hybrid
    # and the comment says so (review of PR #28); the chronicle example covers the reuse.
    assert json.loads(Path(outputs["comparison"]).read_text())["hybrid"] is False
    summary = (tmp_path / "summary.md").read_text(encoding="utf-8")
    assert "no head pair received a baseline trace" in summary


@pytest.mark.parametrize("value", ["false", "0"])  # review: not only the literal "false"
def test_hybrid_off_runs_the_head_without_baseline(repo: Path, tmp_path: Path, value: str) -> None:
    add_agent(repo)
    declare_hybrid(repo)
    base = commit(repo, "base")
    (repo / "agent" / "NOTES.md").write_text("no behaviour change\n", encoding="utf-8")
    commit(repo, "head")

    result, outputs, out = run_action(
        repo, tmp_path, MAGISTRATE_BASE_SHA=base, MAGISTRATE_HYBRID=value
    )

    assert result.returncode == 0, result.stderr
    head_run = load(out / "head" / "run.json")
    assert head_run.mode == "live"
    assert head_run.baseline_run_id is None
    assert json.loads(Path(outputs["comparison"]).read_text())["hybrid"] is False


def test_target_without_hybrid_ignores_the_baseline(repo: Path, tmp_path: Path) -> None:
    add_agent(repo)
    base = commit(repo, "base")
    (repo / "agent" / "NOTES.md").write_text("no behaviour change\n", encoding="utf-8")
    commit(repo, "head")

    result, _, out = run_action(repo, tmp_path, MAGISTRATE_BASE_SHA=base)

    assert result.returncode == 0, result.stderr
    assert "baseline is ignored" in result.stderr
    assert load(out / "head" / "run.json").mode == "live"


# ---------------------------------------------------------------- CI-04, CI-05


def test_publish_runs_only_the_workspace(repo: Path, tmp_path: Path) -> None:
    add_agent(repo)
    head = commit(repo, "main commit")

    result, outputs, out = run_action(
        repo,
        tmp_path,
        MAGISTRATE_PUBLISH="true",
        MAGISTRATE_COMMENT="true",  # publishing never comments
        MAGISTRATE_BASE_SHA="",
    )

    assert result.returncode == 0, result.stderr
    run = load(out / "head" / "run.json")
    assert run.git is not None
    assert run.git.commit == head
    assert outputs["verdict"] == "published"
    assert not (out / "base").exists()
    assert not (out / "comparison.json").exists()
    assert not (out / "comment.md").exists()
    assert "GITHUB_TOKEN" not in result.stderr


def test_published_baseline_is_reused_without_running_the_base(repo: Path, tmp_path: Path) -> None:
    add_agent(repo)
    base = commit(repo, "base")
    published, _, published_out = run_action(
        repo, tmp_path / "publish", MAGISTRATE_PUBLISH="true", MAGISTRATE_BASE_SHA=""
    )
    assert published.returncode == 0, published.stderr
    baseline = tmp_path / "baseline" / "run.json"
    baseline.parent.mkdir()
    shutil.copy(published_out / "head" / "run.json", baseline)
    (repo / "agent" / "NOTES.md").write_text("no behaviour change\n", encoding="utf-8")
    commit(repo, "head")

    # A base commit that does not exist: any attempt to check it out would fail the script.
    result, outputs, out = run_action(
        repo, tmp_path / "pr", MAGISTRATE_BASE_SHA="0" * 40, MAGISTRATE_BASE_RUN=str(baseline)
    )

    assert result.returncode == 0, result.stderr
    assert "reusing the published run" in result.stderr
    assert outputs["verdict"] == "passed"
    assert load(out / "base" / "run.json") == load(baseline)
    assert load(out / "base" / "run.json").git is not None
    assert load(out / "base" / "run.json").git.commit == base  # type: ignore[union-attr]
    assert not (out / "base" / "summary.json").exists()  # the base was not run
    assert load(out / "head" / "run.json").baseline_run_id is None  # the example is not hybrid


def test_a_missing_base_run_file_falls_back_to_running_the_base(repo: Path, tmp_path: Path) -> None:
    add_agent(repo)
    base = commit(repo, "base")
    (repo / "agent" / "NOTES.md").write_text("no behaviour change\n", encoding="utf-8")
    commit(repo, "head")

    result, outputs, out = run_action(
        repo,
        tmp_path,
        MAGISTRATE_BASE_SHA=base,
        MAGISTRATE_BASE_RUN=str(tmp_path / "nothing" / "run.json"),
    )

    assert result.returncode == 0, result.stderr
    assert outputs["verdict"] == "passed"
    assert (out / "base" / "summary.json").is_file()


def spent(path: Path) -> float:
    return float(json.loads(path.read_text(encoding="utf-8"))["spent_usd"])


def test_budget_is_enough(repo: Path, tmp_path: Path) -> None:
    add_agent(repo)
    base = commit(repo, "base")
    (repo / "agent" / "NOTES.md").write_text("no behaviour change\n", encoding="utf-8")
    commit(repo, "head")

    result, outputs, out = run_action(
        repo, tmp_path, MAGISTRATE_BASE_SHA=base, MAGISTRATE_MAX_COST_USD="5"
    )

    assert result.returncode == 0, result.stderr
    assert outputs["verdict"] == "passed"
    assert spent(out / "base" / "summary.json") > 0


def test_budget_exceeded_by_the_base_stops_everything(repo: Path, tmp_path: Path) -> None:
    add_agent(repo)
    base = commit(repo, "base")
    (repo / "agent" / "NOTES.md").write_text("no behaviour change\n", encoding="utf-8")
    commit(repo, "head")

    result, outputs, out = run_action(
        repo,
        tmp_path,
        MAGISTRATE_BASE_SHA=base,
        MAGISTRATE_MAX_COST_USD="0.0001",
        MAGISTRATE_COMMENT="true",
    )

    assert result.returncode == 4, result.stderr
    assert "cost budget was exceeded" in result.stderr
    assert outputs["verdict"] == "budget-exceeded"
    assert not (out / "head").exists()
    assert not (out / "comparison.json").exists()
    assert "GITHUB_TOKEN" not in result.stderr  # no comment attempted


def test_the_head_gets_what_the_base_left(repo: Path, tmp_path: Path) -> None:
    add_agent(repo)
    base = commit(repo, "base")
    (repo / "agent" / "NOTES.md").write_text("no behaviour change\n", encoding="utf-8")
    commit(repo, "head")
    probe, _, probe_out = run_action(
        repo, tmp_path / "probe", MAGISTRATE_BASE_SHA=base, MAGISTRATE_MAX_COST_USD="5"
    )
    assert probe.returncode == 0, probe.stderr
    one_run = spent(probe_out / "base" / "summary.json")

    # Enough for the base and half of the head.
    result, outputs, out = run_action(
        repo,
        tmp_path / "limited",
        MAGISTRATE_BASE_SHA=base,
        MAGISTRATE_MAX_COST_USD=f"{one_run * 1.5:.6f}",
    )

    assert result.returncode == 4, result.stderr
    assert outputs["verdict"] == "budget-exceeded"
    assert "on the head run" in result.stderr
    assert (out / "base" / "run.json").is_file()
    assert not (out / "head" / "run.json").exists()
    assert not (out / "comparison.json").exists()


def test_done_criterion_reused_baseline_and_aborted_budget(repo: Path, tmp_path: Path) -> None:
    """PRD §12, change 11: the main baseline is reused, and a run over the budget is aborted."""
    add_agent(repo)
    commit(repo, "base")
    published, _, published_out = run_action(
        repo, tmp_path / "publish", MAGISTRATE_PUBLISH="true", MAGISTRATE_BASE_SHA=""
    )
    assert published.returncode == 0, published.stderr
    baseline = published_out / "head" / "run.json"
    (repo / "agent" / "NOTES.md").write_text("no behaviour change\n", encoding="utf-8")
    commit(repo, "head")

    # The reused base costs nothing: the whole budget is the head's, and it is not enough.
    result, outputs, out = run_action(
        repo,
        tmp_path / "pr",
        MAGISTRATE_BASE_SHA="0" * 40,
        MAGISTRATE_BASE_RUN=str(baseline),
        MAGISTRATE_MAX_COST_USD="0.0001",
    )

    assert "reusing the published run" in result.stderr
    assert result.returncode == 4, result.stderr
    assert outputs["verdict"] == "budget-exceeded"
    assert "on the head run" in result.stderr
    assert not (out / "base" / "summary.json").exists()
    assert not (out / "head" / "run.json").exists()


def test_a_tiny_budget_still_lets_a_reused_base_run_the_head(repo: Path, tmp_path: Path) -> None:
    add_agent(repo)
    commit(repo, "base")
    published, _, published_out = run_action(
        repo, tmp_path / "publish", MAGISTRATE_PUBLISH="true", MAGISTRATE_BASE_SHA=""
    )
    assert published.returncode == 0, published.stderr
    (repo / "agent" / "NOTES.md").write_text("no behaviour change\n", encoding="utf-8")
    commit(repo, "head")

    # 1e-7 would round to 0.000000 and be taken for "nothing left" before the head ran.
    result, outputs, _ = run_action(
        repo,
        tmp_path / "pr",
        MAGISTRATE_BASE_SHA="0" * 40,
        MAGISTRATE_BASE_RUN=str(published_out / "head" / "run.json"),
        MAGISTRATE_MAX_COST_USD="1e-7",
    )

    assert result.returncode == 4, result.stderr
    assert outputs["verdict"] == "budget-exceeded"
    assert "on the head run" in result.stderr  # the head started; it was not refused up front
    assert "on the base run" not in result.stderr


def test_the_summary_of_each_run_is_in_the_job_log(repo: Path, tmp_path: Path) -> None:
    add_agent(repo)
    base = commit(repo, "base")
    (repo / "agent" / "NOTES.md").write_text("no behaviour change\n", encoding="utf-8")
    commit(repo, "head")

    result, _, out = run_action(repo, tmp_path, MAGISTRATE_BASE_SHA=base)

    assert result.returncode == 0, result.stderr
    for side in ("base", "head"):
        text = (out / side / "summary.json").read_text(encoding="utf-8")
        assert text in result.stderr
