"""Strict YAML loader (design D4)."""

import pytest
from pydantic import JsonValue

from magistrate.datasets._yaml import YamlDocument, YamlError, compose


def load(text: str) -> JsonValue:
    document = compose(text)
    assert document.root is not None
    return document.construct(document.root)


@pytest.mark.parametrize("word", ["yes", "no", "on", "off", "y", "n", "NO", "Yes", "OFF"])
def test_yaml_11_booleans_stay_strings(word: str) -> None:
    assert load(f"answer: {word}") == {"answer": word}


@pytest.mark.parametrize(
    ("text", "expected"),
    [("true", True), ("True", True), ("TRUE", True), ("false", False), ("FALSE", False)],
)
def test_booleans(text: str, expected: bool) -> None:
    assert load(f"a: {text}") == {"a": expected}


def test_prd_scenario_strings() -> None:
    assert load("input: {answer: no, country: NO, date: 2026-11-25}") == {
        "input": {"answer": "no", "country": "NO", "date": "2026-11-25"}
    }


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2026-11-25T10:00:00Z", "2026-11-25T10:00:00Z"),
        ("0o17", 15),
        ("0x1F", 31),
        ("017", 17),
        ("-42", -42),
        ("1_000", "1_000"),
        ("1:30", "1:30"),
        ("1.5", 1.5),
        ("-.5e3", -500.0),
        ("1e3", 1000.0),
        ("~", None),
        ("null", None),
        ("", None),
        ("<<", "<<"),
        ("'true'", "true"),
        ('"1"', "1"),
    ],
)
def test_scalars_follow_yaml_12_core(text: str, expected: JsonValue) -> None:
    value = load(f"a: {text}")

    assert value == {"a": expected}
    assert isinstance(value, dict)
    assert type(value["a"]) is type(expected)


@pytest.mark.parametrize("text", [".nan", ".NaN", ".inf", "-.inf", "+.INF"])
def test_non_finite_floats_are_rejected(text: str) -> None:
    with pytest.raises(YamlError, match="not a finite number"):
        load(f"a: {text}")


def test_overflowing_float_is_rejected() -> None:
    with pytest.raises(YamlError, match="too large"):
        load("a: 1e999")


def test_duplicate_key_is_named_with_line() -> None:
    with pytest.raises(YamlError, match="duplicate key 'tags'") as excinfo:
        load("id: a\ntags: [x]\ninput: {}\ntags: [y]\n")

    assert excinfo.value.line == 4


@pytest.mark.parametrize("key", ["1", "true", "null", "[a]"])
def test_non_string_keys_are_rejected(key: str) -> None:
    with pytest.raises(YamlError, match="keys must be strings"):
        load(f"{key}: x")


@pytest.mark.parametrize("tag", ["!!binary aGk=", "!!python/object:os.system x", "!!str x", "!x a"])
def test_explicit_tags_are_rejected_with_line(tag: str) -> None:
    with pytest.raises(YamlError, match="explicit tags are not supported") as excinfo:
        load(f"id: a\ninput:\n  data: {tag}\n")

    assert excinfo.value.line == 3


def test_aliases_are_rejected() -> None:
    with pytest.raises(YamlError, match="anchors and aliases") as excinfo:
        compose("- &base {x: 1}\n- *base\n")

    assert excinfo.value.line == 2


def test_anchor_without_alias_is_rejected() -> None:
    with pytest.raises(YamlError, match="anchors and aliases"):
        load("a: &x 1")


def test_multiple_documents_are_rejected() -> None:
    with pytest.raises(YamlError, match="single document"):
        compose("a: 1\n---\nb: 2\n")


def test_syntax_error_reports_line() -> None:
    with pytest.raises(YamlError) as excinfo:
        compose("a: [1, 2\nb: 3\n")

    assert excinfo.value.line is not None


def test_empty_document_has_no_root() -> None:
    assert compose("# only a comment\n").root is None


def test_items_expose_their_start_lines() -> None:
    document = compose("# cases\n- id: a\n  input: {}\n\n- id: b\n  input: {}\n")

    items = document.items
    assert items is not None
    assert [YamlDocument.line_of(node) for node in items] == [2, 5]
    assert [YamlDocument.construct(node) for node in items] == [
        {"id": "a", "input": {}},
        {"id": "b", "input": {}},
    ]


def test_items_of_a_mapping_root_is_none() -> None:
    assert compose("cases: []").items is None


def test_items_can_fail_independently() -> None:
    document = compose("- {id: a, input: {}}\n- {id: b, id: c}\n")
    items = document.items
    assert items is not None

    assert YamlDocument.construct(items[0]) == {"id": "a", "input": {}}
    with pytest.raises(YamlError, match="duplicate key 'id'"):
        YamlDocument.construct(items[1])
