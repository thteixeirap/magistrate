"""Importing recorded executions as regression cases (DS-07, ADR-0018).

An importer plugin (entry point group `magistrate.importers`, built-in `builtin.jsonl`) returns
`RecordedExecution`s; this module turns them into dataset cases with one policy for every source
system, and appends them to a JSONL dataset. Importing the same thing twice changes nothing:
a case whose `id` is already in the file, imported from the same execution, is skipped; the same
`id` from another execution (two trace ids with the same slug) is an error, never a silent skip.
"""

import json
import os
import re
import tempfile
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from pydantic import JsonValue, ValidationError

from magistrate.datasets._json import StrictJsonError, loads_strict
from magistrate.datasets.errors import DatasetError, display_path
from magistrate.datasets.reader import read_cases
from magistrate.plugins import EntryPointRegistry
from magistrate_contracts import (
    Case,
    PluginContext,
    PluginParamError,
    RecordedExecution,
    RunImporter,
    RunImporterPlugin,
    TraceRef,
)

__all__ = [
    "IMPORTED_TAG",
    "JSONL",
    "ImportResult",
    "JsonlImporter",
    "RunImportError",
    "append_cases",
    "case_line",
    "execution_to_case",
    "importer_registry",
    "load_executions",
    "to_cases",
]

ENTRY_POINT_GROUP = "magistrate.importers"
IMPORTED_TAG = "imported"
MAX_ID_LENGTH = 128


class RunImportError(Exception):
    """The import cannot be done; the message says why and where."""


# ------------------------------------------------------------------ builtin.jsonl


class JsonlImporter:
    """One `RecordedExecution` per line of a JSONL file."""

    def __init__(self, path: Path, shown: str) -> None:
        self._path = path
        self._shown = shown

    def executions(self) -> list[RecordedExecution]:
        try:
            text = self._path.read_text(encoding="utf-8").removeprefix("\ufeff")
        except (OSError, UnicodeDecodeError) as exc:
            reason = exc.strerror if isinstance(exc, OSError) and exc.strerror else str(exc)
            msg = f"{self._shown}: cannot read: {reason}"
            raise RunImportError(msg) from None
        found = []
        for number, raw in enumerate(text.split("\n"), start=1):
            line = raw.removesuffix("\r")
            if not line.strip():
                continue
            try:
                found.append(RecordedExecution.model_validate(loads_strict(line)))
            except StrictJsonError as exc:
                msg = f"{self._shown}:{number}: {exc.message}"
                raise RunImportError(msg) from None
            except ValidationError as exc:
                first = exc.errors(include_url=False)[0]
                where = ".".join(str(part) for part in first["loc"])
                message = str(first["msg"]).removeprefix("Value error, ")
                msg = f"{self._shown}:{number}: {where + ': ' if where else ''}{message}"
                raise RunImportError(msg) from None
        return found


class _JsonlPlugin:
    """`builtin.jsonl`: parameter `path`, relative to the working directory."""

    def build(self, params: Mapping[str, JsonValue], context: PluginContext, /) -> JsonlImporter:
        for key in params:
            if key != "path":
                raise PluginParamError(key, "unknown parameter")
        raw = params.get("path")
        if raw is None:
            raise PluginParamError("path", "missing required parameter")
        if not isinstance(raw, str) or not raw:
            raise PluginParamError("path", "must be a non-empty string")
        return JsonlImporter(context.root / raw, raw)


JSONL = _JsonlPlugin()


def importer_registry() -> EntryPointRegistry[RunImporterPlugin]:
    return EntryPointRegistry(ENTRY_POINT_GROUP, "run importer", builtins={"builtin.jsonl": JSONL})


def load_executions(importer: RunImporter, kind: str) -> list[RecordedExecution]:
    """Every execution of `importer`; a failure of the plugin is a `RunImportError`."""
    try:
        items: list[object] = list(importer.executions())
    except RunImportError:
        raise
    except Exception as exc:
        msg = f"importer {kind!r} failed: {type(exc).__name__}: {exc}"
        raise RunImportError(msg) from None
    executions = []
    for number, item in enumerate(items, start=1):
        if isinstance(item, RecordedExecution):
            executions.append(item)
            continue
        # A plugin that yields plain dicts (or another model) is validated, not trusted.
        try:
            dump = getattr(item, "model_dump", None)
            data = dump(mode="json") if callable(dump) else item
            executions.append(RecordedExecution.model_validate(data))
        except ValidationError as exc:
            first = exc.errors(include_url=False)[0]
            where = ".".join(str(part) for part in first["loc"]) or "execution"
            msg = (
                f"importer {kind!r} returned an invalid execution (item {number}): "
                f"{where}: {first['msg']}"
            )
            raise RunImportError(msg) from None
    return executions


# ------------------------------------------------------------------ execution -> case


def _slug(trace_ref: TraceRef) -> str:
    text = re.sub(r"[^a-z0-9._:-]", "-", f"{trace_ref.system}-{trace_ref.id}".lower())
    return text.lstrip("._:-")[:MAX_ID_LENGTH]


def _describe(execution: RecordedExecution) -> str:
    return f"{execution.trace_ref.system}/{execution.trace_ref.id}"


def execution_to_case(
    execution: RecordedExecution,
    *,
    tags: Sequence[str] = (),
    expected_from_output: bool = False,
) -> Case:
    """The regression case of `execution` (ADR-0018 D8)."""
    case_id = execution.case_id or _slug(execution.trace_ref)
    expected = execution.expected
    if expected is None and expected_from_output:
        expected = execution.output
    all_tags = list(dict.fromkeys([*execution.tags, *tags, IMPORTED_TAG]))
    metadata: dict[str, JsonValue] = {
        **execution.metadata,
        "imported_from": execution.trace_ref.model_dump(mode="json", exclude_none=True),
    }
    try:
        return Case.model_validate(
            {
                "id": case_id,
                "input": execution.input,
                "expected": expected,
                "tags": all_tags,
                "metadata": metadata,
            }
        )
    except ValidationError as exc:
        first = exc.errors(include_url=False)[0]
        where = ".".join(str(part) for part in first["loc"])
        msg = f"execution {_describe(execution)}: {where}: {first['msg']}"
        raise RunImportError(msg) from None


def to_cases(
    executions: Iterable[RecordedExecution],
    *,
    tags: Sequence[str] = (),
    expected_from_output: bool = False,
) -> list[Case]:
    """The cases of `executions`, in order; repeated ids in the batch are an error."""
    cases = [
        execution_to_case(execution, tags=tags, expected_from_output=expected_from_output)
        for execution in executions
    ]
    seen: set[str] = set()
    repeated: list[str] = []
    for case in cases:
        if case.id in seen and case.id not in repeated:
            repeated.append(case.id)
        seen.add(case.id)
    if repeated:
        msg = f"the batch has repeated case ids: {', '.join(repeated)}"
        raise RunImportError(msg)
    return cases


# ------------------------------------------------------------------ writing


@dataclass(frozen=True, slots=True)
class ImportResult:
    """What an import added (`added`, in order) and what it found already in the file."""

    path: Path
    added: tuple[Case, ...]
    skipped: tuple[str, ...]
    """Ids already in the destination, imported from the same execution."""


def _origin(case: Case) -> tuple[str, str] | None:
    """The (`system`, `id`) of `metadata.imported_from`, when the case has one."""
    source = case.metadata.get("imported_from")
    if not isinstance(source, dict):
        return None
    system, trace_id = source.get("system"), source.get("id")
    if isinstance(system, str) and isinstance(trace_id, str):
        return system, trace_id
    return None


def _new_file_mode() -> int:
    umask = os.umask(0)
    os.umask(umask)
    return 0o666 & ~umask


def case_line(case: Case) -> str:
    data = case.model_dump(mode="json", exclude_defaults=True) | {"id": case.id}
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def append_cases(
    cases: Sequence[Case], destination: Path, *, dry_run: bool = False
) -> ImportResult:
    """Append `cases` to the JSONL file `destination`, skipping ids it already has.

    An id already in the file is skipped only when that case was imported from the same
    execution (`metadata.imported_from`); otherwise the import fails, so two executions whose
    derived ids collide never lose one silently. The file is read first (strictly, like any
    dataset): an invalid one is never touched. The new content is written to a temporary file
    and moved into place with the file's previous mode (or the umask default), so a failure
    leaves the old file as it was.
    """
    if destination.suffix.lower() != ".jsonl":
        msg = f"{display_path(destination)}: only JSONL datasets (.jsonl) can be imported into"
        raise RunImportError(msg)
    existing_text = ""
    known: dict[str, Case] = {}
    if destination.exists():
        try:
            existing_text = destination.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            msg = f"{display_path(destination)}: cannot read: {exc}"
            raise RunImportError(msg) from None
        if existing_text.strip():
            try:
                known = {located.case.id: located.case for located in read_cases(destination)}
            except DatasetError as exc:
                raise RunImportError(str(exc)) from None
    clashes = [
        case.id for case in cases if case.id in known and _origin(known[case.id]) != _origin(case)
    ]
    if clashes:
        msg = (
            f"{display_path(destination)} already has case(s) {', '.join(clashes)} from another "
            "source; give the executions a case_id or import into another file"
        )
        raise RunImportError(msg)
    fresh = [case for case in cases if case.id not in known]
    skipped = tuple(case.id for case in cases if case.id in known)
    result = ImportResult(path=destination, added=tuple(fresh), skipped=skipped)
    if dry_run or not fresh:
        return result
    body = existing_text
    if body and not body.endswith("\n"):
        body += "\n"
    body += "".join(case_line(case) + "\n" for case in fresh)
    try:
        mode = destination.stat().st_mode & 0o7777 if destination.exists() else _new_file_mode()
        destination.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(dir=destination.parent, prefix=".import-", suffix=".tmp")
        temp = Path(temp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
                handle.write(body)
            os.chmod(temp, mode)  # mkstemp creates 0600; keep the dataset readable as before
            os.replace(temp, destination)
        except BaseException:
            temp.unlink(missing_ok=True)
            raise
    except OSError as exc:
        msg = f"{display_path(destination)}: cannot write: {exc.strerror or exc}"
        raise RunImportError(msg) from None
    return result
