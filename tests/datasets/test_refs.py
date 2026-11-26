"""External file references (DS-04, design D1 and D6)."""

import os
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import JsonValue

from magistrate.datasets.hashing import Digest, digest_path
from magistrate.datasets.reader import LocatedCase
from magistrate.datasets.refs import Found, Mismatch, extract, resolve_refs
from magistrate_contracts import Case
from tests.datasets.helpers import write

# Few key names, so generated paths actually hit generated objects.
keys = st.sampled_from(["a", "b", "fixture"])
leaves = st.none() | st.booleans() | st.integers() | st.text(max_size=5)
values: st.SearchStrategy[Any] = st.recursive(
    leaves,
    lambda children: st.lists(children, max_size=3) | st.dictionaries(keys, children, max_size=3),
    max_leaves=12,
)
field_paths = st.builds(
    lambda root, rest: ".".join([root, *rest]),
    st.sampled_from(["input", "expected", "metadata", "input[]"]),
    st.lists(
        st.builds(lambda key, many: key + ("[]" if many else ""), keys, st.booleans()), max_size=3
    ),
)


def navigate(data: JsonValue, field: str) -> JsonValue:
    for part in field.split("."):
        if isinstance(data, list):
            data = data[int(part)]
        else:
            assert isinstance(data, dict)
            data = data[part]
    return data


@given(
    st.fixed_dictionaries({"input": st.dictionaries(keys, values, max_size=3), "expected": values}),
    field_paths,
)
def test_every_found_value_is_at_its_concrete_path(case: dict[str, Any], field_path: str) -> None:
    for result in extract(case, field_path):
        if isinstance(result, Found):
            assert result.value is not None
            assert navigate(case, result.field) == result.value
        else:
            assert isinstance(result, Mismatch)


def test_simple_field() -> None:
    data: dict[str, JsonValue] = {"input": {"fixture": "fixtures/x", "task": "t"}}

    assert extract(data, "input.fixture") == [Found("input.fixture", "fixtures/x")]


def test_list_field() -> None:
    data: dict[str, JsonValue] = {"input": {"attachments": ["docs/a.pdf", None, "docs/b.pdf"]}}

    assert extract(data, "input.attachments[]") == [
        Found("input.attachments.0", "docs/a.pdf"),
        Found("input.attachments.2", "docs/b.pdf"),
    ]


def test_list_of_objects() -> None:
    data: dict[str, JsonValue] = {"input": {"docs": [{"path": "a"}, {"title": "no path"}]}}

    assert extract(data, "input.docs[].path") == [Found("input.docs.0.path", "a")]


@pytest.mark.parametrize("data", [{"input": {}}, {"input": {"fixture": None}}, {"input": {"x": 1}}])
def test_absent_or_null_is_skipped(data: dict[str, JsonValue]) -> None:
    assert extract(data, "input.fixture") == []


def test_non_string_leaf_is_returned_for_the_caller_to_reject() -> None:
    assert extract({"input": {"fixture": 42}}, "input.fixture") == [Found("input.fixture", 42)]


@pytest.mark.parametrize(
    ("data", "field_path", "mismatch"),
    [
        (
            {"input": {"fixture": "x"}},
            "input.fixture.path",
            Mismatch("input.fixture", "expected an object to look up 'path'"),
        ),
        (
            {"input": {"attachments": "a.pdf"}},
            "input.attachments[]",
            Mismatch("input.attachments", "expected a list"),
        ),
    ],
)
def test_shape_mismatch(data: dict[str, JsonValue], field_path: str, mismatch: Mismatch) -> None:
    assert extract(data, field_path) == [mismatch]


def located(case_id: str, line: int = 1, **input_fields: JsonValue) -> LocatedCase:
    return LocatedCase(Case(id=case_id, input=dict(input_fields)), line=line)


@pytest.fixture
def root(tmp_path: Path) -> Path:
    write(tmp_path / "fixtures" / "x" / "main.py", "print(1)\n")
    write(tmp_path / "docs" / "a.pdf", "%PDF a")
    write(tmp_path / "docs" / "b.pdf", "%PDF b")
    return tmp_path.resolve()


def test_resolves_directory_reference(root: Path) -> None:
    refs, issues = resolve_refs(
        root, root / "cases.jsonl", [located("c1", fixture="fixtures/x")], ["input.fixture"]
    )

    assert issues == []
    [ref] = refs
    assert (ref.case_id, ref.field, ref.path) == ("c1", "input.fixture", "fixtures/x")
    assert ref.absolute == root / "fixtures" / "x"
    assert ref.digest.startswith("sha256:")
    assert ref.files == 1


def test_resolves_list_of_files(root: Path) -> None:
    case = located("c1", attachments=["docs/a.pdf", "docs/b.pdf"])

    refs, issues = resolve_refs(root, root / "cases.jsonl", [case], ["input.attachments[]"])

    assert issues == []
    assert [ref.path for ref in refs] == ["docs/a.pdf", "docs/b.pdf"]
    assert refs[0].digest != refs[1].digest


def test_dot_segments_are_normalized(root: Path) -> None:
    cases = [located("c1", fixture="fixtures/./x"), located("c2", fixture="fixtures/x/")]

    refs, _ = resolve_refs(root, root / "cases.jsonl", cases, ["input.fixture"])

    assert {ref.path for ref in refs} == {"fixtures/x"}
    assert refs[0].digest == refs[1].digest


def test_case_without_the_field_has_no_refs(root: Path) -> None:
    refs, issues = resolve_refs(
        root, root / "cases.jsonl", [located("c1", task="t")], ["input.fixture"]
    )

    assert (refs, issues) == ((), [])


def resolve_one_issue(root: Path, value: JsonValue) -> str:
    _, issues = resolve_refs(
        root, root / "cases.jsonl", [located("c1", 3, fixture=value)], ["input.fixture"]
    )
    [issue] = issues
    assert (issue.line, issue.case_id, issue.field) == (3, "c1", "input.fixture")
    return issue.message


def test_missing_reference_shows_resolved_path(root: Path) -> None:
    message = resolve_one_issue(root, "fixtures/nao-existe")

    assert message == f"not found: {root / 'fixtures' / 'nao-existe'}"


@pytest.mark.parametrize("value", ["../segredos/chave.pem", "fixtures/../../x"])
def test_escaping_reference_is_rejected(root: Path, value: str) -> None:
    assert "outside the config directory" in resolve_one_issue(root, value)


@pytest.mark.parametrize("value", ["/etc/passwd", "C:\\Windows", "\\\\server\\share"])
def test_absolute_reference_is_rejected(root: Path, value: str) -> None:
    assert "must be relative" in resolve_one_issue(root, value)


def test_non_string_reference_is_rejected(root: Path) -> None:
    assert resolve_one_issue(root, 42) == "must be a path (string), got 42"


def test_empty_reference_is_rejected(root: Path) -> None:
    assert resolve_one_issue(root, "") == "path is empty"


def test_symlink_escaping_is_rejected(root: Path, tmp_path_factory: pytest.TempPathFactory) -> None:
    outside = tmp_path_factory.mktemp("outside")
    write(outside / "secret.txt", "s")
    os.symlink(outside, root / "fixtures" / "link")

    assert "a symbolic link points to" in resolve_one_issue(root, "fixtures/link/secret.txt")


def test_symlink_inside_is_followed(root: Path) -> None:
    os.symlink(root / "fixtures" / "x", root / "alias")
    refs, issues = resolve_refs(
        root, root / "cases.jsonl", [located("c1", fixture="alias")], ["input.fixture"]
    )

    assert issues == []
    assert refs[0].path == "fixtures/x"


def test_shape_mismatch_becomes_an_issue(root: Path) -> None:
    _, issues = resolve_refs(
        root, root / "cases.jsonl", [located("c1", fixture="x")], ["input.fixture.path"]
    )

    assert issues[0].field == "input.fixture"


def test_unsupported_entry_becomes_an_issue(root: Path) -> None:
    os.mkfifo(root / "fixtures" / "x" / "pipe")

    assert "unsupported file type" in resolve_one_issue(root, "fixtures/x")


def test_each_path_is_digested_once(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[Path] = []

    def counting(path: Path) -> Digest:
        calls.append(path)
        return digest_path(path)

    monkeypatch.setattr("magistrate.datasets.refs.digest_path", counting)
    cases = [located(f"c{i}", fixture="fixtures/x") for i in range(10)]

    refs, _ = resolve_refs(root, root / "cases.jsonl", cases, ["input.fixture"])

    assert len(refs) == 10
    assert calls == [root / "fixtures" / "x"]
