"""The DVC wrapper, with a fake runner (no `dvc`, no network)."""

import sys
from pathlib import Path

import pytest

from magistrate import dvc
from tests.fake_dvc import FakeDvc


def test_add_push_pull_build_the_commands(tmp_path: Path) -> None:
    fake = FakeDvc()

    dvc.add(fake, tmp_path, ["cases.jsonl", "fixtures"])
    dvc.push(fake, tmp_path, ["cases.jsonl"])
    dvc.pull(fake, tmp_path, ["cases.jsonl"], remote="backup")

    assert fake.calls == [
        (("add", "cases.jsonl", "fixtures"), tmp_path),
        (("push", "cases.jsonl"), tmp_path),
        (("pull", "--remote", "backup", "cases.jsonl"), tmp_path),
    ]


def test_get_revision(tmp_path: Path) -> None:
    fake = FakeDvc()

    dvc.get_revision(fake, tmp_path, "evals/cases.jsonl", "HEAD~1", tmp_path / "out.jsonl")

    assert fake.calls == [
        (
            (
                "get",
                ".",
                "evals/cases.jsonl",
                "--rev",
                "HEAD~1",
                "-o",
                str(tmp_path / "out.jsonl"),
            ),
            tmp_path,
        )
    ]


def test_failure_carries_the_dvc_message(tmp_path: Path) -> None:
    fake = FakeDvc(dvc.DvcResult(255, stderr="ERROR: credentials not found\n"))

    with pytest.raises(dvc.DvcFailed) as excinfo:
        dvc.push(fake, tmp_path, ["cases.jsonl"])

    assert excinfo.value.code == 255
    assert excinfo.value.stderr == "ERROR: credentials not found"
    assert "credentials not found" not in str(excinfo.value)
    assert "exit code 255" in str(excinfo.value)


def test_missing_dvc_says_how_to_install(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("magistrate.dvc.shutil.which", lambda _name: None)

    with pytest.raises(dvc.DvcNotInstalled) as excinfo:
        dvc.SubprocessDvc().run(["push"], tmp_path)

    assert "dvc[s3]" in str(excinfo.value)
    assert "dvc[gs]" in str(excinfo.value)


def test_subprocess_runner_forwards_output_to_stderr(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    script = tmp_path / "dvc"
    script.write_text(
        f"#!{sys.executable}\nimport sys\nprint('out')\n"
        "print('err', file=sys.stderr)\nsys.exit(3)\n"
    )
    script.chmod(0o755)
    monkeypatch.setattr("magistrate.dvc.shutil.which", lambda _name: str(script))

    result = dvc.SubprocessDvc().run(["x"], tmp_path)

    captured = capsys.readouterr()
    assert (result.returncode, result.stdout, result.stderr) == (3, "out\n", "err\n")
    assert captured.out == ""
    assert "out" in captured.err
    assert "err" in captured.err


def test_find_repo_root(tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    nested = tmp_path / "a" / "b"
    nested.mkdir(parents=True)

    assert dvc.find_repo_root(nested) == tmp_path
