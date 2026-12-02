"""Real `dvc` against a local-directory remote in `tmp_path`: no network. Skipped without `dvc`."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from magistrate.cli import app
from tests.datasets.helpers import suite_config, write, write_jsonl

pytestmark = pytest.mark.skipif(shutil.which("dvc") is None, reason="dvc is not installed")

runner = CliRunner()


def sh(cwd: Path, *args: str) -> None:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.com",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.com",
        "DVC_NO_ANALYTICS": "1",
    }
    subprocess.run(args, cwd=cwd, env=env, check=True, capture_output=True)  # noqa: S603


def cases(answer: str) -> list[dict[str, object]]:
    return [{"id": "a", "input": {"q": 1}, "expected": answer}, {"id": "b", "input": {}}]


def hash_of(config: Path) -> str:
    result = runner.invoke(app, ["dataset", "validate", "-c", str(config), "--json"])
    assert result.exit_code == 0, result.output
    return str(json.loads(result.stdout)["dataset_hash"])


def test_add_push_pull_round_trip_and_diff_rev(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    remote = tmp_path / "remote"
    repo.mkdir()
    remote.mkdir()
    sh(repo, "git", "init", "-q")
    sh(repo, "dvc", "init", "-q")
    sh(repo, "dvc", "remote", "add", "-d", "local", str(remote))
    write_jsonl(repo / "cases.jsonl", cases("one"))
    config = write(repo / "magistrate.yaml", suite_config())
    before = hash_of(config)

    added = runner.invoke(app, ["dataset", "add", "-c", str(config)])
    assert added.exit_code == 0, added.output
    sh(repo, "git", "add", "-A")
    sh(repo, "git", "commit", "-q", "-m", "dataset v1")
    pushed = runner.invoke(app, ["dataset", "push", "-c", str(config)])
    assert pushed.exit_code == 0, pushed.output

    (repo / "cases.jsonl").unlink()
    shutil.rmtree(repo / ".dvc" / "cache")
    pulled = runner.invoke(app, ["dataset", "pull", "-c", str(config), "--json"])
    assert pulled.exit_code == 0, pulled.output
    assert json.loads(pulled.stdout)["dataset_hash"] == before

    write_jsonl(repo / "cases.jsonl", cases("two"))
    diff = runner.invoke(app, ["dataset", "diff", "--rev", "HEAD", "-c", str(config), "--json"])
    assert diff.exit_code == 0, diff.output
    assert json.loads(diff.stdout)["changed"] == [{"id": "a", "fields": ["expected"]}]
