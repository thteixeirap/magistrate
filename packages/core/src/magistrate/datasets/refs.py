"""External file references declared in `dataset.refs` (DS-04, design D1 and D6)."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from pydantic import JsonValue

from magistrate.datasets._paths import PathRuleError, resolve_inside
from magistrate.datasets.errors import Issue
from magistrate.datasets.hashing import Digest, UnsupportedEntryError, digest_path
from magistrate.datasets.reader import LocatedCase

__all__ = ["Found", "Mismatch", "ResolvedRef", "extract", "resolve_refs"]


@dataclass(frozen=True, slots=True)
class Found:
    """A value at a concrete field path, e.g. `input.attachments.1`."""

    field: str
    value: JsonValue


@dataclass(frozen=True, slots=True)
class Mismatch:
    """The case does not have the shape the field path expects."""

    field: str
    message: str


@dataclass(frozen=True, slots=True)
class ResolvedRef:
    """One reference of one case: the path as written, where it resolves and its digest."""

    case_id: str
    field: str
    """Concrete field path, e.g. `input.fixture` or `input.attachments.0`."""
    path: str
    """Relative to the config directory, POSIX: the form that goes into the hash."""
    absolute: Path
    digest: str
    files: int


def _segments(field_path: str) -> list[tuple[str, bool]]:
    return [
        (segment.removesuffix("[]"), segment.endswith("[]")) for segment in field_path.split(".")
    ]


def extract(case: dict[str, JsonValue], field_path: str) -> list[Found | Mismatch]:
    """Every value a field path selects in a case; absent and null values are skipped."""
    results: list[Found | Mismatch] = []
    _walk(case, _segments(field_path), "", results)
    return results


def _walk(
    value: JsonValue,
    segments: Sequence[tuple[str, bool]],
    prefix: str,
    results: list[Found | Mismatch],
) -> None:
    if not segments:
        results.append(Found(prefix, value))
        return
    (name, is_list), rest = segments[0], segments[1:]
    if not isinstance(value, dict):
        results.append(Mismatch(prefix, f"expected an object to look up {name!r}"))
        return
    child = value.get(name)
    field = f"{prefix}.{name}" if prefix else name
    if child is None:
        return
    if not is_list:
        _walk(child, rest, field, results)
        return
    if not isinstance(child, list):
        results.append(Mismatch(field, "expected a list"))
        return
    for index, item in enumerate(child):
        if item is not None:
            _walk(item, rest, f"{field}.{index}", results)


def resolve_refs(
    root: Path,
    dataset_path: Path,
    cases: Iterable[LocatedCase],
    field_paths: Sequence[str],
) -> tuple[tuple[ResolvedRef, ...], list[Issue]]:
    """Resolve and digest every reference; each referenced path is digested once."""
    refs: list[ResolvedRef] = []
    issues: list[Issue] = []
    digests: dict[Path, Digest] = {}
    for located in cases:
        case = located.case
        data: dict[str, JsonValue] = {
            "input": case.input,
            "expected": case.expected,
            "metadata": case.metadata,
        }

        def issue(field: str, message: str, located: LocatedCase = located) -> Issue:
            return Issue(
                file=dataset_path,
                line=located.line,
                item=located.item,
                case_id=located.case.id,
                field=field,
                message=message,
            )

        for field_path in field_paths:
            for result in extract(data, field_path):
                if isinstance(result, Mismatch):
                    issues.append(issue(result.field, result.message))
                    continue
                if not isinstance(result.value, str):
                    message = f"must be a path (string), got {result.value!r}"
                    issues.append(issue(result.field, message))
                    continue
                try:
                    absolute, relative = resolve_inside(root, result.value)
                    if absolute not in digests:
                        digests[absolute] = digest_path(absolute)
                except (PathRuleError, UnsupportedEntryError) as exc:
                    issues.append(issue(result.field, str(exc)))
                    continue
                except OSError as exc:
                    issues.append(issue(result.field, f"cannot read {absolute}: {exc.strerror}"))
                    continue
                digest = digests[absolute]
                refs.append(
                    ResolvedRef(
                        case_id=case.id,
                        field=result.field,
                        path=relative,
                        absolute=absolute,
                        digest=digest.value,
                        files=digest.files,
                    )
                )
    return tuple(refs), issues
