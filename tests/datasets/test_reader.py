"""Reading dataset files into validated cases (DS-01, DS-02)."""

import json
from pathlib import Path

import pytest

from magistrate.datasets import DatasetError
from magistrate.datasets.reader import read_cases
from tests.datasets.helpers import write, write_jsonl

THREE_CASES = [
    {"id": "a", "input": {"q": "1"}},
    {"id": "b", "input": {"q": "2"}, "expected": "x", "tags": ["t"]},
    {"id": "c", "input": {"q": "3"}, "metadata": {"source": "prod"}},
]

THREE_CASES_YAML = """\
- id: a
  input: {q: "1"}
- id: b
  input: {q: "2"}
  expected: x
  tags: [t]
- id: c
  input: {q: "3"}
  metadata: {source: prod}
"""


def issues_of(path: Path) -> list[str]:
    with pytest.raises(DatasetError) as excinfo:
        read_cases(path)
    return [str(issue) for issue in excinfo.value.issues]


def test_jsonl_with_trailing_blank_line(tmp_path: Path) -> None:
    path = write_jsonl(tmp_path / "cases.jsonl", THREE_CASES)
    path.write_text(path.read_text() + "\n   \n", encoding="utf-8")

    cases = read_cases(path)

    assert [located.case.id for located in cases] == ["a", "b", "c"]
    assert [located.line for located in cases] == [1, 2, 3]
    assert all(located.item is None for located in cases)


def test_jsonl_with_crlf_and_bom(tmp_path: Path) -> None:
    path = tmp_path / "cases.jsonl"
    body = "\r\n".join(json.dumps(case) for case in THREE_CASES)
    path.write_bytes(("﻿" + body).encode("utf-8"))

    assert [located.case.id for located in read_cases(path)] == ["a", "b", "c"]


def test_line_separator_inside_a_string_is_not_a_new_line(tmp_path: Path) -> None:
    separator = "\u2028"
    path = write(tmp_path / "cases.jsonl", '{"id": "a", "input": {"q": "x' + separator + 'y"}}\n')

    [located] = read_cases(path)

    assert located.case.input == {"q": f"x{separator}y"}


@pytest.mark.parametrize("name", ["cases.yaml", "cases.yml", "CASES.YAML"])
def test_yaml_equals_jsonl(tmp_path: Path, name: str) -> None:
    jsonl = read_cases(write_jsonl(tmp_path / "cases.jsonl", THREE_CASES))
    yaml = read_cases(write(tmp_path / name, THREE_CASES_YAML))

    assert [located.case for located in yaml] == [located.case for located in jsonl]
    assert [(located.item, located.line) for located in yaml] == [(1, 1), (2, 3), (3, 7)]


def test_unknown_extension_lists_accepted(tmp_path: Path) -> None:
    [message] = issues_of(write(tmp_path / "cases.csv", "id,input\n"))

    assert ".jsonl, .yaml, .yml" in message


def test_missing_file(tmp_path: Path) -> None:
    [message] = issues_of(tmp_path / "nope.jsonl")

    assert "file not found" in message


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("cases.jsonl", "\n  \n\n"),
        ("cases.jsonl", ""),
        ("cases.yaml", "[]\n"),
        ("cases.yaml", "# nothing yet\n"),
    ],
)
def test_empty_dataset(tmp_path: Path, name: str, content: str) -> None:
    [message] = issues_of(write(tmp_path / name, content))

    assert "dataset has no cases" in message


def test_yaml_root_mapping(tmp_path: Path) -> None:
    [message] = issues_of(write(tmp_path / "cases.yaml", "cases:\n  - id: a\n"))

    assert "must be a list of cases" in message


def test_yaml_syntax_error_is_file_level(tmp_path: Path) -> None:
    [message] = issues_of(write(tmp_path / "cases.yaml", "- id: a\n  input: [1, 2\n"))

    assert "cases.yaml:" in message


def test_typo_points_at_line_id_and_field(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    cases = [*THREE_CASES, {"id": "refund-007", "input": {}, "expcted": 1}]

    [message] = issues_of(write_jsonl(tmp_path / "cases.jsonl", cases))

    assert message == "cases.jsonl:4: [refund-007] expcted: Extra inputs are not permitted"


def test_every_error_is_reported(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    lines = [
        '{"id": "a", "input": {}}',
        '{"id": "b", "input": {},,}',
        '{"id": "c", "input": {}}',
        '{"id": "d", "input": {}}',
        '{"id": "with space", "input": {}}',
    ]

    messages = issues_of(write(tmp_path / "cases.jsonl", "\n".join(lines)))

    assert len(messages) == 2
    assert messages[0].startswith("cases.jsonl:2: invalid JSON")
    assert messages[1].startswith("cases.jsonl:5: [with space] id: String should match pattern")


def test_repeated_id_names_every_line(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    cases = [{"id": f"c{i}", "input": {}} for i in range(7)]
    cases[0]["id"] = cases[6]["id"] = "refund-007"

    [message] = issues_of(write_jsonl(tmp_path / "cases.jsonl", cases))

    assert message == "cases.jsonl:1: [refund-007] id: id 'refund-007' is repeated at lines 1, 7"


def test_repeated_id_in_yaml_names_items(tmp_path: Path) -> None:
    [message] = issues_of(write(tmp_path / "cases.yaml", "- {id: a, input: {}}\n" * 2))

    assert "is repeated at items 1 (line 1), 2 (line 2)" in message


def test_yaml_error_points_at_item_and_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    content = THREE_CASES_YAML.replace('  input: {q: "3"}\n', "")

    [message] = issues_of(write(tmp_path / "cases.yaml", content))

    assert message == "cases.yaml:7: item 3 [c] input: Field required"


def test_yaml_value_errors_point_at_their_item(tmp_path: Path) -> None:
    content = (
        "- {id: a, input: {}}\n- id: b\n  input: {data: !!binary aGk=}\n- {id: c, input: {}}\n"
    )

    with pytest.raises(DatasetError) as excinfo:
        read_cases(write(tmp_path / "cases.yaml", content))

    [issue] = excinfo.value.issues
    assert (issue.item, issue.line) == (2, 3)
    assert "explicit tags" in issue.message


def test_duplicate_key_in_jsonl(tmp_path: Path) -> None:
    path = write(tmp_path / "cases.jsonl", '{"id": "a", "input": {}, "input": {"x": 1}}\n')

    [message] = issues_of(path)

    assert "duplicate key 'input'" in message


def test_nan_in_jsonl(tmp_path: Path) -> None:
    [message] = issues_of(
        write(tmp_path / "cases.jsonl", '{"id": "a", "input": {}, "expected": NaN}')
    )

    assert ":1: NaN is not a valid JSON number" in message


def test_case_that_is_not_an_object(tmp_path: Path) -> None:
    [message] = issues_of(write(tmp_path / "cases.jsonl", '["a"]\n'))

    assert ":1: " in message
    assert "dictionary" in message
