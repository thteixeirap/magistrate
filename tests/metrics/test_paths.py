"""Paths into JSON values (design D5, spec "Seleção do valor avaliado")."""

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import JsonValue

from magistrate.metrics.paths import MISSING, Missing, PathSyntaxError, parse_path, select

json_values = st.recursive(
    st.none() | st.booleans() | st.integers() | st.floats(allow_nan=False) | st.text(),
    lambda children: (
        st.lists(children, max_size=4)
        | st.dictionaries(
            st.text(alphabet="abcxyz_-", min_size=1, max_size=4), children, max_size=4
        )
    ),
    max_leaves=20,
)


@st.composite
def value_and_path(draw: st.DrawFn) -> tuple[JsonValue, tuple[str, ...], JsonValue]:
    """A value, a path that exists in it, and the subvalue at that path."""
    value = draw(json_values)
    path: list[str] = []
    current = value
    while draw(st.booleans()):
        if isinstance(current, list) and current:
            index = draw(st.integers(0, len(current) - 1))
            path.append(str(index))
            current = current[index]
        elif isinstance(current, dict) and current:
            key = draw(st.sampled_from(sorted(current)))
            path.append(key)
            current = current[key]
        else:
            break
    return value, tuple(path), current


@given(value_and_path())
def test_selecting_a_generated_path_gives_the_subvalue(
    generated: tuple[JsonValue, tuple[str, ...], JsonValue],
) -> None:
    value, path, expected = generated

    assert select(value, path) == expected
    if path:
        assert select(value, parse_path(".".join(path))) == expected


def test_output_field() -> None:
    output: JsonValue = {"tool": "create_refund", "args": {"order_id": "123"}}

    assert select(output, parse_path("args.order_id")) == "123"


def test_list_index() -> None:
    assert select({"steps": ["search", "answer"]}, parse_path("steps.1")) == "answer"


@pytest.mark.parametrize(
    ("value", "path"),
    [
        ({"tool": "create_refund"}, "args.order_id"),
        ({"steps": ["search"]}, "steps.1"),
        ({"steps": {"1": "x"}}, "steps.1"),
        ({"steps": ["a"]}, "steps.first"),
        ("text", "a"),
        (None, "a"),
    ],
)
def test_missing_field(value: JsonValue, path: str) -> None:
    assert select(value, parse_path(path)) is MISSING


def test_null_is_not_missing() -> None:
    assert select({"a": None}, ("a",)) is None


def test_empty_path_selects_everything() -> None:
    assert select({"a": 1}, ()) == {"a": 1}


@pytest.mark.parametrize("raw", ["", ".", "a.", ".a", "a..b"])
def test_malformed_paths(raw: str) -> None:
    with pytest.raises(PathSyntaxError):
        parse_path(raw)


def test_missing_is_a_falsy_singleton() -> None:
    assert Missing() is MISSING
    assert not MISSING
    assert repr(MISSING) == "MISSING"


def test_non_ascii_digits_are_keys() -> None:
    assert select({"٣": "x"}, ("٣",)) == "x"
