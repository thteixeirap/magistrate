"""Paths into JSON values: `args.order_id`, `steps.1` (design D5).

A path is a non-empty sequence of `.`-separated, non-empty segments. A segment made only of
digits indexes a list; any other segment is an object key. Keys containing `.` cannot be
addressed. Selecting a path that does not exist gives `MISSING`, which is not `None` (the JSON
`null`).
"""

from typing import Final, final

from pydantic import JsonValue

__all__ = ["MISSING", "Missing", "PathSyntaxError", "parse_path", "select"]


@final
class Missing:
    """The type of `MISSING`: the path does not exist in the value."""

    _instance: "Missing | None" = None

    def __new__(cls) -> "Missing":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __repr__(self) -> str:
        return "MISSING"

    def __bool__(self) -> bool:
        return False


MISSING: Final = Missing()


class PathSyntaxError(ValueError):
    """A malformed path: empty, or with an empty segment."""


def parse_path(raw: str) -> tuple[str, ...]:
    """Split `raw` into its segments; raises `PathSyntaxError` when it is malformed."""
    if not raw:
        msg = "path is empty"
        raise PathSyntaxError(msg)
    segments = tuple(raw.split("."))
    if any(not segment for segment in segments):
        msg = f"path {raw!r} has an empty segment"
        raise PathSyntaxError(msg)
    return segments


def _is_index(segment: str) -> bool:
    return segment.isascii() and segment.isdigit()


def select(value: JsonValue, path: tuple[str, ...]) -> JsonValue | Missing:
    """The value at `path` inside `value` (all of it for an empty path), or `MISSING`."""
    current = value
    for segment in path:
        if _is_index(segment):
            index = int(segment)
            if not isinstance(current, list) or index >= len(current):
                return MISSING
            current = current[index]
        else:
            if not isinstance(current, dict) or segment not in current:
                return MISSING
            current = current[segment]
    return current
