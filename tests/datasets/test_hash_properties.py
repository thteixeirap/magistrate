"""Properties of `dataset_hash` (DS-03, DS-04): what must not change it, and what must."""

import json
import shutil
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from hypothesis import given, settings
from hypothesis import strategies as st

from magistrate.datasets import load_dataset

# Characters that survive both JSON and YAML untouched. YAML (PyYAML) refuses most control
# characters, folds U+2028/U+2029 like line breaks, and JSON escapes surrogates in pairs.
_text = st.text(st.characters(exclude_categories=("Cs", "Cc", "Cn", "Co", "Zl", "Zp")), max_size=8)
_scalars = (
    st.none()
    | st.booleans()
    | st.integers(min_value=-(10**12), max_value=10**12)
    | st.floats(allow_nan=False, allow_infinity=False)
    | _text
)
_values: st.SearchStrategy[Any] = st.recursive(
    _scalars,
    lambda children: st.lists(children, max_size=3) | st.dictionaries(_text, children, max_size=3),
    max_leaves=8,
)
_objects = st.dictionaries(_text, _values, max_size=3)
_case = st.fixed_dictionaries(
    {"id": st.from_regex(r"\A[a-z0-9][a-z0-9._:-]{0,12}\Z"), "input": _objects},
    optional={
        "expected": _values,
        "tags": st.lists(_text.filter(bool), unique=True, max_size=3),
        "metadata": _objects,
    },
)
datasets = st.lists(_case, min_size=1, max_size=5, unique_by=lambda case: str(case["id"]))

# Directories have no dot and files always have one, so a path is never both.
files = st.dictionaries(
    st.from_regex(r"\A[a-z]{1,6}(/[a-z]{1,6}){0,2}\.(py|txt)\Z"),
    st.binary(max_size=64),
    min_size=1,
    max_size=4,
)


def reverse_keys(value: Any) -> Any:  # noqa: ANN401
    if isinstance(value, dict):
        return {key: reverse_keys(value[key]) for key in sorted(value, reverse=True)}
    if isinstance(value, list):
        return [reverse_keys(item) for item in value]
    return value


def as_jsonl(cases: list[dict[str, Any]]) -> str:
    return "".join(json.dumps(case, sort_keys=True) + "\n" for case in cases)


def as_yaml(cases: list[dict[str, Any]], indent: int) -> str:
    """A YAML list whose items are JSON (flow) documents, indented and with comments."""
    out = ["# generated dataset\n"]
    for case in cases:
        body = json.dumps(reverse_keys(case), ensure_ascii=False, indent=indent)
        out.append("- " + body.replace("\n", "\n  ") + "  # a case\n\n")
    return "".join(out)


@contextmanager
def workdir() -> Iterator[Path]:
    with tempfile.TemporaryDirectory() as name:
        yield Path(name)


def jsonl_hash(root: Path, cases: list[dict[str, Any]], name: str = "cases.jsonl") -> str:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(as_jsonl(cases), encoding="utf-8")
    return load_dataset(path, root=root).hash


# These tests write to disk: timing varies with the machine, so no per-example deadline.
@settings(deadline=None)
@given(datasets, st.randoms(use_true_random=False), st.integers(min_value=0, max_value=4))
def test_format_order_and_layout_do_not_matter(
    cases: list[dict[str, Any]],
    random: Any,  # noqa: ANN401
    indent: int,
) -> None:
    shuffled = list(cases)
    random.shuffle(shuffled)
    with workdir() as root:
        reference = jsonl_hash(root, cases)
        assert jsonl_hash(root, shuffled, "other/name.jsonl") == reference
        yaml_path = root / "cases.yaml"
        yaml_path.write_text(as_yaml(shuffled, indent), encoding="utf-8")
        assert load_dataset(yaml_path, root=root).hash == reference


@settings(deadline=None)
@given(datasets, st.data())
def test_any_case_change_changes_the_hash(cases: list[dict[str, Any]], data: st.DataObject) -> None:
    index = data.draw(st.integers(min_value=0, max_value=len(cases) - 1))
    changed = [dict(case) for case in cases]
    mutation = data.draw(st.sampled_from(["metadata", "tag", "input", "id", "remove", "add"]))
    target = changed[index]
    match mutation:
        case "metadata":
            target["metadata"] = {**target.get("metadata", {}), "§mutated": 1}
        case "tag":
            target["tags"] = [*target.get("tags", []), "§new-tag"]
        case "input":
            target["input"] = {**target["input"], "§k": [target["input"]]}
        case "id":
            target["id"] = target["id"] + "-x"
        case "remove":
            changed.pop(index)
        case _:
            changed.append({"id": "zz-new-case", "input": {}})
    if not changed or (mutation == "id" and target["id"] in {case["id"] for case in cases}):
        return
    with workdir() as root:
        assert jsonl_hash(root, changed) != jsonl_hash(root, cases)


def write_tree(root: Path, tree: dict[str, bytes]) -> None:
    for name, content in tree.items():
        path = root / "fixtures" / "f" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)


def fixture_hash(root: Path) -> str:
    path = root / "cases.jsonl"
    path.write_text('{"id": "c", "input": {"fixture": "fixtures/f"}}\n', encoding="utf-8")
    return load_dataset(path, root=root, refs=["input.fixture"]).hash


@settings(max_examples=50, deadline=None)
@given(files, st.data())
def test_fixture_changes_change_the_hash(tree: dict[str, bytes], data: st.DataObject) -> None:
    name = data.draw(st.sampled_from(sorted(tree)))
    change = data.draw(st.sampled_from(["byte", "add", "rename", "remove"]))
    with workdir() as root:
        write_tree(root, tree)
        before = fixture_hash(root)
        path = root / "fixtures" / "f" / name
        match change:
            case "byte":
                content = path.read_bytes()
                position = data.draw(st.integers(min_value=0, max_value=max(len(content) - 1, 0)))
                flipped = bytes([content[position] ^ 1]) if content else b"x"
                path.write_bytes(content[:position] + flipped + content[position + 1 :])
            case "add":
                path.with_name(path.name + ".new").write_bytes(b"")
            case "rename":
                path.rename(path.with_name("renamed-" + path.name))
            case _:
                path.unlink()
        assert fixture_hash(root) != before


@settings(max_examples=30, deadline=None)
@given(files)
def test_checkout_location_does_not_matter(tree: dict[str, bytes]) -> None:
    with workdir() as first, workdir() as second:
        write_tree(first, tree)
        reference = fixture_hash(first)
        copy = shutil.copytree(first, second / "some" / "deeper" / "checkout")
        assert fixture_hash(copy) == reference
