"""JSON equality and the score check by type (design D6, spec "Score conforme o tipo")."""

import math
import re

import pytest
from pydantic import JsonValue

from magistrate.metrics.values import ScoreTypeError, check, json_equal
from magistrate_contracts import MetricType


@pytest.mark.parametrize(
    ("left", "right", "equal"),
    [
        (True, 1, False),
        (False, 0, False),
        (True, True, True),
        (1, 1.0, True),
        ({"a": 1, "b": [1, 2]}, {"b": [1, 2], "a": 1}, True),
        ({"a": 1}, {"a": 1, "b": 2}, False),
        ([1, 2], [2, 1], False),
        ([1], [1, 1], False),
        ("a", "A", False),
        (None, None, True),
        (None, 0, False),
        ("1", 1, False),
    ],
)
def test_json_equal(left: JsonValue, right: JsonValue, equal: bool) -> None:
    assert json_equal(left, right) is equal
    assert json_equal(right, left) is equal


def test_ignore_case_at_any_depth() -> None:
    assert json_equal({"tool": ["Create_Refund"]}, {"tool": ["create_refund"]}, ignore_case=True)
    assert not json_equal("Create_Refund", "create_refund")


def test_ignore_case_uses_casefold() -> None:
    assert json_equal("Straße", "STRASSE", ignore_case=True)


@pytest.mark.parametrize(
    ("score", "metric_type", "expected"),
    [
        (None, "binary", None),
        (True, "binary", 1.0),
        (False, "continuous", 0.0),
        (1, "binary", 1.0),
        (0.0, "binary", 0.0),
        (0.82, "continuous", 0.82),
        (-3, "continuous", -3.0),
        (4.0, "ordinal", 4),
        (3, "ordinal", 3),
    ],
)
def test_valid_scores(score: object, metric_type: MetricType, expected: float | None) -> None:
    assert check(score, metric_type) == expected


def test_ordinal_becomes_an_integer() -> None:
    assert type(check(4.0, "ordinal")) is int


@pytest.mark.parametrize(
    ("score", "metric_type", "message"),
    [
        (0.5, "binary", "0.5 is not a binary score (0 or 1)"),
        (2, "binary", "2 is not a binary score"),
        (4.5, "ordinal", "4.5 is not an ordinal score"),
        (math.nan, "continuous", "nan is not a finite number"),
        (math.inf, "continuous", "inf is not a finite number"),
        (10**400, "continuous", "is not a finite number"),
        ("0.5", "continuous", "str '0.5' is not a number"),
        ([1], "continuous", "list [1] is not a number"),
    ],
)
def test_invalid_scores(score: object, metric_type: MetricType, message: str) -> None:
    with pytest.raises(ScoreTypeError, match=re.escape(message)):
        check(score, metric_type)


def test_long_values_are_shortened_in_the_message() -> None:
    with pytest.raises(ScoreTypeError) as excinfo:
        check("x" * 500, "continuous")

    assert len(str(excinfo.value)) < 80
