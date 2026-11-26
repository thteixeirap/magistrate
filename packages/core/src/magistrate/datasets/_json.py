"""Strict JSON parsing (design D4): duplicate keys and non-finite numbers are errors."""

import json

from pydantic import JsonValue

__all__ = ["StrictJsonError", "loads_strict"]


class StrictJsonError(ValueError):
    """Invalid JSON for a dataset. `column` is 1-based when known."""

    def __init__(self, message: str, column: int | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.column = column


def _reject_duplicates(pairs: list[tuple[str, JsonValue]]) -> dict[str, JsonValue]:
    result: dict[str, JsonValue] = {}
    for key, value in pairs:
        if key in result:
            msg = f"duplicate key {key!r}"
            raise StrictJsonError(msg)
        result[key] = value
    return result


def _reject_constant(name: str) -> JsonValue:
    msg = f"{name} is not a valid JSON number"
    raise StrictJsonError(msg)


def loads_strict(text: str) -> JsonValue:
    """Parse one JSON document, rejecting duplicate keys and `NaN`/`Infinity`/`-Infinity`."""
    try:
        value: JsonValue = json.loads(
            text, object_pairs_hook=_reject_duplicates, parse_constant=_reject_constant
        )
    except json.JSONDecodeError as exc:
        raise StrictJsonError(f"invalid JSON: {exc.msg}", column=exc.colno) from None
    return value
