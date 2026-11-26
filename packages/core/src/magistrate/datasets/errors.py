"""Errors of the dataset loader: every problem found in a file, each with its location."""

import os
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

__all__ = ["DatasetError", "Issue"]


def display_path(path: Path) -> str:
    """The path relative to the working directory when it is below it, else absolute."""
    try:
        return os.fspath(path.relative_to(Path.cwd()))
    except ValueError:
        return os.fspath(path)


@dataclass(frozen=True, slots=True)
class Issue:
    """One problem: `file:line: item N [case-id] field: message`, omitting what is unknown.

    `line` is 1-based; `item` is the 1-based position of the case in a YAML list (JSONL lines
    already identify the case, so it stays `None` there).
    """

    file: Path
    message: str
    line: int | None = None
    item: int | None = None
    case_id: str | None = None
    field: str | None = None

    def __str__(self) -> str:
        location = display_path(self.file)
        if self.line is not None:
            location += f":{self.line}"
        subject = [
            part
            for part in (
                f"item {self.item}" if self.item is not None else None,
                f"[{self.case_id}]" if self.case_id is not None else None,
                self.field,
            )
            if part
        ]
        prefix = f"{location}: " + (" ".join(subject) + ": " if subject else "")
        return prefix + self.message


class DatasetError(Exception):
    """The config or the dataset is invalid. `issues` holds every problem found, in file order."""

    def __init__(self, issues: Iterable[Issue]) -> None:
        self.issues = tuple(issues)
        if not self.issues:
            msg = "DatasetError needs at least one issue"
            raise ValueError(msg)
        super().__init__(str(self))

    def __str__(self) -> str:
        count = len(self.issues)
        header = "1 problem found" if count == 1 else f"{count} problems found"
        return "\n".join([header, *(f"  {issue}" for issue in self.issues)])
