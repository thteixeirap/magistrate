"""Error formatting of the dataset loader."""

from pathlib import Path

import pytest

from magistrate.datasets import DatasetError, Issue


def test_full_issue(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    issue = Issue(
        file=tmp_path / "cases.jsonl",
        line=4,
        case_id="refund-007",
        field="expcted",
        message="unknown field",
    )

    assert str(issue) == "cases.jsonl:4: [refund-007] expcted: unknown field"


def test_yaml_item_issue(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    issue = Issue(file=tmp_path / "d" / "cases.yaml", line=12, item=3, field="input", message="m")

    assert str(issue) == f"{Path('d') / 'cases.yaml'}:12: item 3 input: m"


def test_file_level_issue_outside_cwd(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "work").mkdir()
    monkeypatch.chdir(tmp_path / "work")
    issue = Issue(file=tmp_path / "cases.csv", message="unsupported extension")

    assert str(issue) == f"{tmp_path / 'cases.csv'}: unsupported extension"


def test_error_lists_every_issue(tmp_path: Path) -> None:
    issues = [Issue(file=tmp_path / "a", message="one"), Issue(file=tmp_path / "a", message="two")]

    error = DatasetError(issues)

    assert error.issues == tuple(issues)
    lines = str(error).splitlines()
    assert lines[0] == "2 problems found"
    assert lines[1].endswith(": one")
    assert lines[2].endswith(": two")


def test_single_issue_header(tmp_path: Path) -> None:
    assert str(DatasetError([Issue(file=tmp_path, message="x")])).startswith("1 problem found\n")


def test_error_needs_an_issue() -> None:
    with pytest.raises(ValueError, match="at least one issue"):
        DatasetError([])
