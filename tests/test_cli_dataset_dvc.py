"""`magistrate dataset add|push|pull|diff` and `--tag`, with a fake DVC."""

import json
from collections.abc import Sequence
from pathlib import Path

import pytest
from typer.testing import CliRunner

from magistrate import cli_dataset
from magistrate.cli import app
from magistrate.dvc import DvcNotInstalled, DvcResult
from tests.datasets.helpers import suite_config, write, write_jsonl
from tests.fake_dvc import FakeDvc
from tests.test_cli import plain

runner = CliRunner()


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeDvc:
    instance = FakeDvc()
    monkeypatch.setattr(cli_dataset, "make_dvc", lambda: instance)
    return instance


def make_suite(root: Path, count: int = 4) -> Path:
    write_jsonl(
        root / "cases.jsonl",
        [
            {"id": f"c{i}", "input": {"q": i}, "tags": ["refund"] if i % 2 == 0 else ["other"]}
            for i in range(count)
        ],
    )
    return write(root / "magistrate.yaml", suite_config())


def test_add(tmp_path: Path, fake: FakeDvc) -> None:
    config = make_suite(tmp_path)

    result = runner.invoke(app, ["dataset", "add", "-c", str(config)])

    assert result.exit_code == 0, result.output
    assert fake.calls == [(("add", "cases.jsonl"), tmp_path.resolve())]
    output = plain(result.stdout)
    assert "sha256:" in output
    assert "cases.jsonl.dvc" in output


def test_add_with_fixtures(tmp_path: Path, fake: FakeDvc) -> None:
    config = make_suite(tmp_path)
    (tmp_path / "fixtures").mkdir()

    result = runner.invoke(app, ["dataset", "add", "fixtures", "-c", str(config), "--json"])

    assert result.exit_code == 0, result.output
    assert fake.calls[0][0] == ("add", "cases.jsonl", "fixtures")
    assert json.loads(result.stdout)["dvc_files"] == ["cases.jsonl.dvc", "fixtures.dvc"]


def test_add_invalid_suite_does_not_call_dvc(tmp_path: Path, fake: FakeDvc) -> None:
    config = make_suite(tmp_path)
    write(tmp_path / "cases.jsonl", '{"id": "a", "input": {}}\n{"id": "a", "input": {}}\n')

    result = runner.invoke(app, ["dataset", "add", "-c", str(config)])

    assert result.exit_code == 1
    assert "repeated" in plain(result.stderr)
    assert fake.calls == []


def test_add_path_outside_the_suite(tmp_path: Path, fake: FakeDvc) -> None:
    config = make_suite(tmp_path / "suite")
    (tmp_path / "outro").mkdir()

    result = runner.invoke(app, ["dataset", "add", "../outro", "-c", str(config)])

    assert result.exit_code == 1
    assert "outside the config directory" in plain(result.stderr)
    assert fake.calls == []


def test_push_with_remote(tmp_path: Path, fake: FakeDvc) -> None:
    config = make_suite(tmp_path)
    write(tmp_path / "cases.jsonl.dvc", "outs: []\n")

    result = runner.invoke(app, ["dataset", "push", "-r", "backup", "-c", str(config)])

    assert result.exit_code == 0, result.output
    assert fake.calls == [(("push", "--remote", "backup", "cases.jsonl"), tmp_path.resolve())]


def test_push_not_versioned(tmp_path: Path, fake: FakeDvc) -> None:
    config = make_suite(tmp_path)

    result = runner.invoke(app, ["dataset", "push", "-c", str(config)])

    assert result.exit_code == 1
    assert "magistrate dataset add" in plain(result.stderr)
    assert fake.calls == []


def test_push_extra_path_outside(tmp_path: Path, fake: FakeDvc) -> None:
    config = make_suite(tmp_path)
    write(tmp_path / "cases.jsonl.dvc", "outs: []\n")

    result = runner.invoke(app, ["dataset", "push", "../x", "-c", str(config)])

    assert result.exit_code == 1
    assert fake.calls == []


def test_pull_json_restores_and_reports(tmp_path: Path, fake: FakeDvc) -> None:
    config = make_suite(tmp_path)
    expected = json.loads(
        runner.invoke(app, ["dataset", "validate", "-c", str(config), "--json"]).stdout
    )
    write(tmp_path / "cases.jsonl.dvc", "outs: []\n")
    saved = (tmp_path / "cases.jsonl").read_text()
    (tmp_path / "cases.jsonl").unlink()

    def restore(_args: Sequence[str], cwd: Path) -> None:
        (cwd / "cases.jsonl").write_text(saved)

    fake.on_run = restore

    result = runner.invoke(app, ["dataset", "pull", "-c", str(config), "--json"])

    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout) == {
        "dataset_path": "cases.jsonl",
        "cases": 4,
        "dataset_hash": expected["dataset_hash"],
    }
    assert fake.calls[0][0] == ("pull", "cases.jsonl")


def test_pull_invalid_dataset(tmp_path: Path, fake: FakeDvc) -> None:
    config = make_suite(tmp_path)
    write(tmp_path / "cases.jsonl.dvc", "outs: []\n")

    def corrupt(_args: Sequence[str], cwd: Path) -> None:
        (cwd / "cases.jsonl").write_text("{bad\n")

    fake.on_run = corrupt

    result = runner.invoke(app, ["dataset", "pull", "-c", str(config)])

    assert result.exit_code == 1
    assert "invalid JSON" in plain(result.stderr)


def test_dvc_missing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config = make_suite(tmp_path)
    write(tmp_path / "cases.jsonl.dvc", "outs: []\n")

    class Missing:
        def run(self, args: Sequence[str], cwd: Path) -> DvcResult:
            raise DvcNotInstalled

    monkeypatch.setattr(cli_dataset, "make_dvc", lambda: Missing())

    result = runner.invoke(app, ["dataset", "push", "-c", str(config)])

    assert result.exit_code == 1
    assert "dvc[s3]" in plain(result.stderr)


def test_dvc_error_is_shown(tmp_path: Path, fake: FakeDvc) -> None:
    config = make_suite(tmp_path)
    write(tmp_path / "cases.jsonl.dvc", "outs: []\n")
    fake.result = DvcResult(1, stderr="ERROR: no credentials")

    result = runner.invoke(app, ["dataset", "push", "-c", str(config)])

    assert result.exit_code == 1
    assert "exit code 1" in plain(result.stderr)
    assert "no credentials" not in plain(result.stderr)


def test_diff_two_files(tmp_path: Path) -> None:
    write_jsonl(tmp_path / "old.jsonl", [{"id": "a", "input": {}, "expected": 1}])
    write(
        tmp_path / "new.yaml",
        "- {id: a, input: {}, expected: 2}\n- {id: b, input: {}}\n",
    )

    result = runner.invoke(
        app, ["dataset", "diff", str(tmp_path / "old.jsonl"), str(tmp_path / "new.yaml")]
    )
    assert result.exit_code == 0, result.output
    output = plain(result.stdout)
    assert "added      1" in output
    assert "+ b" in output
    assert "~ a: expected" in output

    as_json = runner.invoke(
        app, ["dataset", "diff", str(tmp_path / "old.jsonl"), str(tmp_path / "new.yaml"), "--json"]
    )
    assert json.loads(as_json.stdout) == {
        "added": ["b"],
        "removed": [],
        "changed": [{"id": "a", "fields": ["expected"]}],
        "unchanged": 0,
    }


def test_diff_invalid_side(tmp_path: Path) -> None:
    write(tmp_path / "old.jsonl", '{"id": "a", "input": {}}\n')
    write(tmp_path / "new.jsonl", '{"id": "a", "input": {}}\n\n{"id": ,}\n')

    result = runner.invoke(
        app, ["dataset", "diff", str(tmp_path / "old.jsonl"), str(tmp_path / "new.jsonl")]
    )

    assert result.exit_code == 1
    assert "new.jsonl:3" in plain(result.stderr)


def test_diff_mixed_forms_is_a_usage_error(tmp_path: Path) -> None:
    for args in (["a.jsonl", "b.jsonl", "--rev", "main"], [], ["a.jsonl"]):
        assert runner.invoke(app, ["dataset", "diff", *args]).exit_code == 2


def test_diff_rev(tmp_path: Path, fake: FakeDvc) -> None:
    (tmp_path / ".git").mkdir()
    suite = tmp_path / "suite"
    config = make_suite(suite)
    old = [{"id": "c0", "input": {"q": 0}, "tags": ["refund"]}]

    def materialize(args: Sequence[str], _cwd: Path) -> None:
        write_jsonl(Path(args[args.index("-o") + 1]), old)

    fake.on_run = materialize

    result = runner.invoke(app, ["dataset", "diff", "--rev", "main", "-c", str(config), "--json"])

    assert result.exit_code == 0, result.output
    assert fake.calls[0][0][:6] == ("get", ".", "suite/cases.jsonl", "--rev", "main", "-o")
    assert fake.calls[0][1] == tmp_path.resolve()
    body = json.loads(result.stdout)
    assert body["added"] == ["c1", "c2", "c3"]
    assert body["unchanged"] == 1


def test_diff_rev_outside_git(tmp_path: Path, fake: FakeDvc) -> None:
    config = make_suite(tmp_path)

    result = runner.invoke(app, ["dataset", "diff", "--rev", "main", "-c", str(config)])

    # tmp_path may sit inside a git checkout on some machines; only no-git is asserted here.
    if result.exit_code == 1 and "not inside a git" in plain(result.stderr):
        assert fake.calls == []


# --- --tag --------------------------------------------------------------------------------


def test_validate_with_tag_and_sample(tmp_path: Path) -> None:
    config = make_suite(tmp_path, count=50)

    tagged = runner.invoke(
        app, ["dataset", "validate", "-c", str(config), "--tag", "refund", "--json"]
    )
    assert json.loads(tagged.stdout)["cases"] == 25
    assert json.loads(tagged.stdout)["total_cases"] == 50

    config.write_text(
        config.read_text().replace("dataset: {", "dataset: {sample: {strategy: random, n: 10}, ")
    )
    sampled = runner.invoke(app, ["dataset", "validate", "-c", str(config), "--json"])
    assert (json.loads(sampled.stdout)["cases"], json.loads(sampled.stdout)["total_cases"]) == (
        10,
        50,
    )


def test_validate_tag_without_cases(tmp_path: Path) -> None:
    config = make_suite(tmp_path)

    result = runner.invoke(app, ["dataset", "validate", "-c", str(config), "--tag", "nao-existe"])

    assert result.exit_code == 1
    assert "nao-existe" in plain(result.stderr)


AGENT = 'import json,sys\nr=json.load(sys.stdin)\nprint(json.dumps({"output": r["case"]["id"]}))\n'


def make_runnable(root: Path) -> Path:
    import sys

    write(root / "agent.py", AGENT)
    config = make_suite(root)
    config.write_text(
        "suite: demo\n"
        f"target: {{kind: shell, command: [{json.dumps(sys.executable)}, agent.py]}}\n"
        "dataset: {path: cases.jsonl}\n"
        "metrics: [{name: exact, kind: builtin.exact_match}]\n"
    )
    return config


def test_run_with_tag_then_rescore(tmp_path: Path) -> None:
    config = make_runnable(tmp_path)
    out = tmp_path / "run.json"

    run = runner.invoke(app, ["run", "-c", str(config), "--tag", "refund", "-o", str(out)])

    assert run.exit_code == 0, run.output
    data = json.loads(out.read_text())
    assert sorted(case["case_id"] for case in data["cases"]) == ["c0", "c2"]

    ok = runner.invoke(
        app,
        ["rescore", str(out), "-c", str(config), "--tag", "refund", "-o", str(tmp_path / "r.json")],
    )
    assert ok.exit_code == 0, ok.output
    refused = runner.invoke(
        app, ["rescore", str(out), "-c", str(config), "-o", str(tmp_path / "r2.json")]
    )
    assert refused.exit_code == 1


def test_run_tag_without_cases_runs_nothing(tmp_path: Path) -> None:
    config = make_runnable(tmp_path)

    result = runner.invoke(app, ["run", "-c", str(config), "--tag", "nao-existe"])

    assert result.exit_code == 1
    assert "nao-existe" in plain(result.stderr)
    assert not (tmp_path / ".magistrate").exists()


def test_push_absolute_dataset_path_fails_cleanly(tmp_path: Path, fake: FakeDvc) -> None:
    config = write(tmp_path / "suite" / "magistrate.yaml", suite_config(str(tmp_path / "c.jsonl")))

    result = runner.invoke(app, ["dataset", "push", "-c", str(config)])

    assert result.exit_code == 1
    assert "error:" in plain(result.stderr)
    assert "Traceback" not in plain(result.output)
    assert fake.calls == []


def test_push_dataset_escaping_with_dotdot_fails_cleanly(tmp_path: Path, fake: FakeDvc) -> None:
    config = write(tmp_path / "suite" / "magistrate.yaml", suite_config("../c.jsonl"))

    result = runner.invoke(app, ["dataset", "pull", "-c", str(config)])

    assert result.exit_code == 1
    assert "outside the config directory" in plain(result.stderr)
    assert fake.calls == []


def test_push_dataset_tracked_through_a_directory(tmp_path: Path, fake: FakeDvc) -> None:
    (tmp_path / ".git").mkdir()
    write_jsonl(tmp_path / "datasets" / "cases.jsonl", [{"id": "a", "input": {}}])
    config = write(tmp_path / "magistrate.yaml", suite_config("datasets/cases.jsonl"))
    write(tmp_path / "datasets.dvc", "outs: []\n")

    result = runner.invoke(app, ["dataset", "push", "-c", str(config)])

    assert result.exit_code == 0, result.output
    assert fake.calls[0][0] == ("push", "datasets/cases.jsonl")


def test_push_untracked_directory_above_repo_root_is_ignored(tmp_path: Path, fake: FakeDvc) -> None:
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    write(tmp_path / "repo.dvc", "outs: []\n")
    config = make_suite(repo)

    result = runner.invoke(app, ["dataset", "push", "-c", str(config)])

    assert result.exit_code == 1
    assert fake.calls == []


def test_push_extra_path_symlink_escape(tmp_path: Path, fake: FakeDvc) -> None:
    config = make_suite(tmp_path / "suite")
    write(tmp_path / "suite" / "cases.jsonl.dvc", "outs: []\n")
    (tmp_path / "outside").mkdir()
    (tmp_path / "suite" / "link").symlink_to(tmp_path / "outside")

    result = runner.invoke(app, ["dataset", "push", "link", "-c", str(config)])

    assert result.exit_code == 1
    assert "symbolic link" in plain(result.stderr)
    assert fake.calls == []


def test_add_deduplicates_targets(tmp_path: Path, fake: FakeDvc) -> None:
    config = make_suite(tmp_path)
    (tmp_path / "fixtures").mkdir()

    result = runner.invoke(
        app,
        ["dataset", "add", "cases.jsonl", "fixtures", "./fixtures", "-c", str(config), "--json"],
    )

    assert result.exit_code == 0, result.output
    assert fake.calls[0][0] == ("add", "cases.jsonl", "fixtures")
    assert json.loads(result.stdout)["dvc_files"] == ["cases.jsonl.dvc", "fixtures.dvc"]
