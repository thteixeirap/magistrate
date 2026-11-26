"""Strict JSON parsing (design D4)."""

import pytest

from magistrate.datasets._json import StrictJsonError, loads_strict


def test_nested_json_is_parsed() -> None:
    text = '{"id": "a", "input": {"x": [1, 2.5, true, null, "s"]}, "tags": []}'

    assert loads_strict(text) == {
        "id": "a",
        "input": {"x": [1, 2.5, True, None, "s"]},
        "tags": [],
    }


def test_int_and_float_are_kept_apart() -> None:
    value = loads_strict('{"a": 1, "b": 1.0}')

    assert isinstance(value, dict)
    assert type(value["a"]) is int
    assert type(value["b"]) is float


@pytest.mark.parametrize(
    "text",
    ['{"id": "a", "input": {}, "input": {"x": 1}}', '{"input": {"x": 1, "x": 2}}'],
)
def test_duplicate_key_is_named(text: str) -> None:
    with pytest.raises(StrictJsonError, match=r"duplicate key '(input|x)'"):
        loads_strict(text)


@pytest.mark.parametrize("constant", ["NaN", "Infinity", "-Infinity"])
def test_non_finite_constants_are_rejected(constant: str) -> None:
    with pytest.raises(StrictJsonError, match=f"{constant} is not a valid JSON number"):
        loads_strict(f'{{"expected": {constant}}}')


def test_malformed_json_reports_column() -> None:
    with pytest.raises(StrictJsonError, match="invalid JSON") as excinfo:
        loads_strict('{"id": "a",, }')

    assert excinfo.value.column == 12  # the second comma
