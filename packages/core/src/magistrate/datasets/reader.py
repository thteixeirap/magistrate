"""Reading a dataset file into validated cases, collecting every problem (DS-01, DS-02).

The format comes from the extension: `.jsonl` (one case per line, blank lines ignored) or
`.yaml`/`.yml` (a list of cases). Problems with the file itself (missing, unknown extension,
YAML syntax, root that is not a list, no cases) stop at once; problems with cases are collected
and raised together, each with its line (and its item, in YAML).
"""

from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from pydantic import JsonValue, ValidationError

from magistrate.datasets._files import read_text, validation_issues
from magistrate.datasets._json import StrictJsonError, loads_strict
from magistrate.datasets._yaml import YamlDocument, YamlError, compose
from magistrate.datasets.errors import DatasetError, Issue
from magistrate_contracts import Case

__all__ = ["SUPPORTED_EXTENSIONS", "LocatedCase", "read_cases"]

SUPPORTED_EXTENSIONS = (".jsonl", ".yaml", ".yml")


@dataclass(frozen=True, slots=True)
class LocatedCase:
    """A validated case and where it was read from."""

    case: Case
    line: int
    item: int | None = None


@dataclass(frozen=True, slots=True)
class _Item:
    line: int
    item: int | None
    value: JsonValue = None
    error: Issue | None = None


def read_cases(path: Path) -> tuple[LocatedCase, ...]:
    """The cases of a dataset file, in file order; raises `DatasetError` with every problem."""
    suffix = path.suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        accepted = ", ".join(SUPPORTED_EXTENSIONS)
        message = f"unsupported dataset extension {path.suffix!r}; accepted: {accepted}"
        raise DatasetError([Issue(file=path, message=message)])
    text = read_text(path)
    items = _jsonl_items(path, text) if suffix == ".jsonl" else _yaml_items(path, text)
    if not items:
        raise DatasetError([Issue(file=path, message="dataset has no cases")])
    return _validate(path, items)


def _jsonl_items(path: Path, text: str) -> list[_Item]:
    items = []
    # Split on "\n" only: `str.splitlines` would also split on U+2028, valid inside JSON strings.
    for number, raw in enumerate(text.split("\n"), start=1):
        line = raw.removesuffix("\r")
        if not line.strip():
            continue
        try:
            items.append(_Item(line=number, item=None, value=loads_strict(line)))
        except StrictJsonError as exc:
            error = Issue(file=path, line=number, message=exc.message)
            items.append(_Item(line=number, item=None, error=error))
    return items


def _yaml_items(path: Path, text: str) -> list[_Item]:
    try:
        document = compose(text)
    except YamlError as exc:
        raise DatasetError([Issue(file=path, line=exc.line, message=exc.message)]) from None
    if document.root is None:
        return []
    nodes = document.items
    if nodes is None:
        line = YamlDocument.line_of(document.root)
        issue = Issue(file=path, line=line, message="a YAML dataset must be a list of cases")
        raise DatasetError([issue])
    items = []
    for position, node in enumerate(nodes, start=1):
        start = YamlDocument.line_of(node)
        try:
            items.append(_Item(line=start, item=position, value=YamlDocument.construct(node)))
        except YamlError as exc:
            error = Issue(file=path, line=exc.line or start, item=position, message=exc.message)
            items.append(_Item(line=start, item=position, error=error))
    return items


def _readable_id(value: JsonValue) -> str | None:
    if isinstance(value, dict) and isinstance(value.get("id"), str):
        return str(value["id"])
    return None


def _validate(path: Path, items: list[_Item]) -> tuple[LocatedCase, ...]:
    issues: list[Issue] = []
    cases: list[LocatedCase] = []
    for entry in items:
        if entry.error is not None:
            issues.append(entry.error)
            continue
        case_id = _readable_id(entry.value)
        try:
            case = Case.model_validate(entry.value)
        except ValidationError as exc:
            issues.extend(
                validation_issues(exc, path, line=entry.line, item=entry.item, case_id=case_id)
            )
            continue
        cases.append(LocatedCase(case=case, line=entry.line, item=entry.item))

    issues.extend(_repeated_ids(path, cases))
    if issues:
        issues.sort(key=lambda issue: issue.line or 0)
        raise DatasetError(issues)
    return tuple(cases)


def _repeated_ids(path: Path, cases: list[LocatedCase]) -> list[Issue]:
    seen: dict[str, list[LocatedCase]] = defaultdict(list)
    for located in cases:
        seen[located.case.id].append(located)
    issues = []
    for case_id, occurrences in seen.items():
        if len(occurrences) < 2:
            continue
        if occurrences[0].item is None:
            where = "lines " + ", ".join(str(o.line) for o in occurrences)
        else:
            where = "items " + ", ".join(f"{o.item} (line {o.line})" for o in occurrences)
        first = occurrences[0]
        issues.append(
            Issue(
                file=path,
                line=first.line,
                item=first.item,
                case_id=case_id,
                field="id",
                message=f"id {case_id!r} is repeated at {where}",
            )
        )
    return issues
