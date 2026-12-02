"""Case-by-case diff (DS-05)."""

from pathlib import Path

import pytest

from magistrate.datasets import DatasetError
from magistrate.datasets.diff import diff_cases, diff_files
from magistrate_contracts import Case
from tests.datasets.helpers import write, write_jsonl


def case(case_id: str, **fields: object) -> Case:
    return Case.model_validate({"id": case_id, "input": {"q": 1}, **fields})


def test_changed_fields_are_leaf_paths() -> None:
    old = [case("refund-007", expected={"answer": "a", "n": 1}), case("refund-010", tags=["x"])]
    new = [
        case("refund-007", expected={"answer": "b", "n": 1}),
        case("refund-010", tags=["x", "smoke"]),
    ]

    diff = diff_cases(old, new)

    assert [(c.id, c.fields) for c in diff.changed] == [
        ("refund-007", ("expected.answer",)),
        ("refund-010", ("tags",)),
    ]
    assert diff.added == diff.removed == ()
    assert diff.unchanged == 0


def test_added_removed_and_unchanged_are_sorted() -> None:
    old = [case("z"), case("refund-003"), case("keep")]
    new = [case("refund-051"), case("a-new"), case("keep")]

    diff = diff_cases(old, new)

    assert diff.added == ("a-new", "refund-051")
    assert diff.removed == ("refund-003", "z")
    assert diff.unchanged == 1


def test_added_and_removed_keys_are_fields() -> None:
    diff = diff_cases([case("a", metadata={"x": 1})], [case("a", metadata={"y": 1})])

    assert diff.changed[0].fields == ("metadata.x", "metadata.y")


def test_formatting_order_and_format_do_not_matter(tmp_path: Path) -> None:
    write_jsonl(
        tmp_path / "old.jsonl",
        [{"id": "a", "input": {"q": 1, "r": 2}, "tags": ["t"]}, {"id": "b", "input": {}}],
    )
    write(
        tmp_path / "new.yaml",
        "- id: b\n  input: {}\n- tags: [t]\n  input: {r: 2, q: 1}\n  id: a\n",
    )

    diff = diff_files(tmp_path / "old.jsonl", tmp_path / "new.yaml")

    assert (diff.added, diff.removed, diff.changed, diff.unchanged) == ((), (), (), 2)


def test_invalid_side_names_file_and_line(tmp_path: Path) -> None:
    write(tmp_path / "old.jsonl", '{"id": "a", "input": {}}\n')
    write(tmp_path / "bad.jsonl", '{"id": "a", "input": {}}\n\n{"id": ,}\n')

    with pytest.raises(DatasetError) as excinfo:
        diff_files(tmp_path / "old.jsonl", tmp_path / "bad.jsonl")

    assert excinfo.value.issues[0].line == 3
    assert excinfo.value.issues[0].file.name == "bad.jsonl"
