"""Case-by-case diff of two datasets (DS-05, design D4).

Cases are compared by `id`, on the parsed content (the same form that enters the hash), so
formatting, key order, case order and the file format (JSONL or YAML) never show as changes.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from pydantic import JsonValue

from magistrate.datasets.reader import read_cases
from magistrate_contracts import Case

__all__ = ["ChangedCase", "DatasetDiff", "diff_cases", "diff_files"]


@dataclass(frozen=True, slots=True)
class ChangedCase:
    """A case present on both sides whose content differs, with the changed leaf paths."""

    id: str
    fields: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class DatasetDiff:
    """Everything below is sorted by `id`."""

    added: tuple[str, ...]
    removed: tuple[str, ...]
    changed: tuple[ChangedCase, ...]
    unchanged: int


def _changed_paths(old: JsonValue, new: JsonValue, prefix: str, out: list[str]) -> None:
    if isinstance(old, dict) and isinstance(new, dict):
        for key in sorted(old.keys() | new.keys()):
            path = f"{prefix}.{key}" if prefix else key
            if key not in old or key not in new:
                out.append(path)
            else:
                _changed_paths(old[key], new[key], path, out)
    elif old != new or type(old) is not type(new):
        out.append(prefix)


def diff_cases(old: Iterable[Case], new: Iterable[Case]) -> DatasetDiff:
    """Compare two sets of cases by `id`."""
    before = {case.id: case.model_dump(mode="json") for case in old}
    after = {case.id: case.model_dump(mode="json") for case in new}
    changed: list[ChangedCase] = []
    unchanged = 0
    for case_id in sorted(before.keys() & after.keys()):
        fields: list[str] = []
        _changed_paths(before[case_id], after[case_id], "", fields)
        if fields:
            changed.append(ChangedCase(case_id, tuple(fields)))
        else:
            unchanged += 1
    return DatasetDiff(
        added=tuple(sorted(after.keys() - before.keys())),
        removed=tuple(sorted(before.keys() - after.keys())),
        changed=tuple(changed),
        unchanged=unchanged,
    )


def diff_files(old: Path, new: Path) -> DatasetDiff:
    """Diff two dataset files; a side that is invalid raises `DatasetError` with its issues."""
    return diff_cases(
        (located.case for located in read_cases(old)),
        (located.case for located in read_cases(new)),
    )
