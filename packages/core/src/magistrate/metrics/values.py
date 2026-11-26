"""Equality of JSON values and checking a score against the metric type (design D6)."""

import math
from numbers import Real

from pydantic import JsonValue

from magistrate_contracts import MetricType

__all__ = ["ScoreTypeError", "check", "json_equal"]


class ScoreTypeError(ValueError):
    """A scorer returned a value its metric type does not allow."""


def json_equal(left: JsonValue, right: JsonValue, *, ignore_case: bool = False) -> bool:
    """JSON value equality: key order does not matter, `1 == 1.0`, `true != 1`.

    With `ignore_case`, two strings are compared case-insensitively, at any depth.
    """
    # `bool` first: in Python `True == 1`.
    if isinstance(left, bool) or isinstance(right, bool):
        return isinstance(left, bool) and isinstance(right, bool) and left == right
    if isinstance(left, int | float) and isinstance(right, int | float):
        return left == right
    if isinstance(left, str) and isinstance(right, str):
        return left.casefold() == right.casefold() if ignore_case else left == right
    if isinstance(left, dict) and isinstance(right, dict):
        return left.keys() == right.keys() and all(
            json_equal(left[key], right[key], ignore_case=ignore_case) for key in left
        )
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(
            json_equal(a, b, ignore_case=ignore_case) for a, b in zip(left, right, strict=True)
        )
    return left is None and right is None


def check(score: object, metric_type: MetricType) -> float | None:
    """The score as stored in `run.json`; raises `ScoreTypeError` when the type forbids it.

    `None` passes (no score); a boolean is 1 or 0; anything else must be a finite real number,
    0 or 1 for `binary` and an integer for `ordinal`.
    """
    if score is None:
        return None
    if isinstance(score, bool):
        return 1.0 if score else 0.0
    if not isinstance(score, Real):
        msg = f"{type(score).__name__} {_short(score)} is not a number"
        raise ScoreTypeError(msg)
    try:
        value = float(score)
    except OverflowError:
        value = math.inf
    if not math.isfinite(value):
        msg = f"{_short(score)} is not a finite number"
        raise ScoreTypeError(msg)
    if metric_type == "binary" and value not in (0.0, 1.0):
        msg = f"{_short(score)} is not a binary score (0 or 1)"
        raise ScoreTypeError(msg)
    if metric_type == "ordinal":
        if not value.is_integer():
            msg = f"{_short(score)} is not an ordinal score (an integer)"
            raise ScoreTypeError(msg)
        return int(value)
    return value


def _short(value: object) -> str:
    text = repr(value)
    return text if len(text) <= 40 else text[:39] + "…"
