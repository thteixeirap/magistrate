"""`load_suite` and `load_dataset`: the loader's entry points (design D7)."""

import dataclasses
from pathlib import Path

import pytest

from magistrate.datasets import DatasetError, load_dataset, load_suite
from tests.datasets.helpers import chronicle_suite, suite_config, write, write_jsonl


def test_complete_result(tmp_path: Path) -> None:
    suite = load_suite(chronicle_suite(tmp_path))

    assert suite.config.suite == "chronicle-coding-tasks"
    assert suite.root == tmp_path.resolve()
    assert [case.id for case in suite.dataset.cases] == ["fizzbuzz-py-001"]
    assert suite.dataset.hash.startswith("sha256:")
    assert len(suite.dataset.hash) == len("sha256:") + 64
    [ref] = suite.dataset.refs
    assert (ref.case_id, ref.field, ref.path) == (
        "fizzbuzz-py-001",
        "input.fixture",
        "fixtures/fizzbuzz-py",
    )
    assert ref.digest.startswith("sha256:")
    assert suite.dataset.referenced_paths == ("fixtures/fizzbuzz-py",)


def test_case_keeps_the_path_as_written(tmp_path: Path) -> None:
    config = chronicle_suite(tmp_path)
    dataset = tmp_path / "evals" / "datasets" / "coding-tasks.yaml"
    dataset.write_text(
        dataset.read_text().replace("fixtures/fizzbuzz-py", "./fixtures/fizzbuzz-py")
    )

    suite = load_suite(config)

    assert suite.dataset.cases[0].input["fixture"] == "./fixtures/fizzbuzz-py"
    assert suite.dataset.refs[0].path == "fixtures/fizzbuzz-py"


def test_result_is_immutable(tmp_path: Path) -> None:
    suite = load_suite(chronicle_suite(tmp_path))

    with pytest.raises(dataclasses.FrozenInstanceError):
        suite.dataset.hash = "sha256:" + "0" * 64  # type: ignore[misc]
    with pytest.raises(dataclasses.FrozenInstanceError):
        suite.dataset = suite.dataset  # type: ignore[misc]
    assert isinstance(suite.dataset.cases, tuple)
    assert isinstance(suite.dataset.refs, tuple)


def test_cases_keep_file_order_but_hash_does_not(tmp_path: Path) -> None:
    cases = [{"id": name, "input": {}} for name in ["c", "a", "b"]]
    forward = load_dataset(write_jsonl(tmp_path / "f.jsonl", cases))
    backward = load_dataset(write_jsonl(tmp_path / "b.jsonl", cases[::-1]))

    assert [case.id for case in forward.cases] == ["c", "a", "b"]
    assert forward.hash == backward.hash


def test_defaults_do_not_change_the_hash(tmp_path: Path) -> None:
    explicit = [
        {"schema_version": 1, "id": "a", "input": {}, "expected": None, "tags": [], "metadata": {}}
    ]

    assert (
        load_dataset(write_jsonl(tmp_path / "a.jsonl", explicit)).hash
        == load_dataset(write_jsonl(tmp_path / "b.jsonl", [{"id": "a", "input": {}}])).hash
    )


def test_refs_change_the_hash(tmp_path: Path) -> None:
    path = chronicle_suite(tmp_path)
    with_refs = load_suite(path).dataset.hash
    path.write_text(path.read_text().replace("  refs: [input.fixture]\n", ""))

    assert load_suite(path).dataset.hash != with_refs


def test_references_are_resolved_only_for_valid_datasets(tmp_path: Path) -> None:
    write(
        tmp_path / "cases.jsonl",
        '{"id": "a", "input": {"fixture": "missing"}}\n{"id": "a b", "input": {}}\n',
    )
    config = write(tmp_path / "magistrate.yaml", suite_config(refs=["input.fixture"]))

    with pytest.raises(DatasetError) as excinfo:
        load_suite(config)

    assert [issue.field for issue in excinfo.value.issues] == ["id"]


def test_reference_issues_are_reported_together(tmp_path: Path) -> None:
    write_jsonl(
        tmp_path / "cases.jsonl",
        [
            {"id": "a", "input": {"fixture": "missing"}},
            {"id": "b", "input": {}},
            {"id": "c", "input": {"fixture": 42}},
        ],
    )
    config = write(tmp_path / "magistrate.yaml", suite_config(refs=["input.fixture"]))

    with pytest.raises(DatasetError) as excinfo:
        load_suite(config)

    assert [(issue.line, issue.case_id) for issue in excinfo.value.issues] == [(1, "a"), (3, "c")]


def test_load_dataset_defaults_root_to_its_directory(tmp_path: Path) -> None:
    write(tmp_path / "data" / "fixture.txt", "x")
    path = write_jsonl(
        tmp_path / "data" / "cases.jsonl", [{"id": "a", "input": {"f": "fixture.txt"}}]
    )

    dataset = load_dataset(path, refs=["input.f"])

    assert dataset.refs[0].path == "fixture.txt"
