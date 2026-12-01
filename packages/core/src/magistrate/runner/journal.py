"""The journal of a run: its pairs on disk as they finish, to resume it (RUN-10, ADR-0012 D4).

JSON Lines in `.magistrate/runs/<run_id>/journal.jsonl`: a header, one line per finished pair
(the unscored `CaseResult`, flushed at once) and one `segment_s` line per executed stretch,
written even when the run is cancelled or aborted. It is local state, not a boundary between
repositories: versioned by its own `journal` field and not published as a schema.
"""

import contextlib
import json
import os
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import IO, Any

from pydantic import ValidationError

from magistrate_contracts import CaseResult

__all__ = [
    "JOURNAL_NAME",
    "JOURNAL_VERSION",
    "JournalError",
    "JournalHeader",
    "JournalState",
    "JournalWriter",
    "journal_path",
    "read_journal",
    "remove_journal",
    "resolve_journal",
]

JOURNAL_NAME = "journal.jsonl"
JOURNAL_VERSION = 1


class JournalError(ValueError):
    """The journal cannot be used: missing, unreadable, malformed or of another run."""


@dataclass(frozen=True, slots=True)
class JournalHeader:
    run_id: str
    created_at: datetime
    suite: str
    config_hash: str
    dataset_hash: str
    mode: str
    baseline_run_id: str | None
    target_version: str | None

    def to_json(self) -> dict[str, Any]:
        data = asdict(self)
        data["created_at"] = self.created_at.isoformat().replace("+00:00", "Z")
        return {"journal": JOURNAL_VERSION, **data}

    def differences(self, other: "JournalHeader") -> list[str]:
        """The names of the fields that decide whether two runs are the same run."""
        names = (
            "suite",
            "config_hash",
            "dataset_hash",
            "mode",
            "baseline_run_id",
            "target_version",
        )
        return [name for name in names if getattr(self, name) != getattr(other, name)]


@dataclass(frozen=True, slots=True)
class JournalState:
    header: JournalHeader
    results: list[CaseResult] = field(default_factory=list)
    duration_s: float = 0.0
    """The sum of the executed stretches."""
    size: int = 0
    """Bytes of the valid part of the file (a truncated last line is left out)."""
    path: Path = Path(JOURNAL_NAME)

    def check(self, requested: JournalHeader) -> None:
        """Raise `JournalError` naming the field that differs from the run asked for."""
        differing = self.header.differences(requested)
        if differing:
            name = differing[0]
            msg = (
                f"the journal {self.path} is of another run: {name} differs "
                f"(journal {getattr(self.header, name)!r}, requested "
                f"{getattr(requested, name)!r})"
            )
            raise JournalError(msg)


def journal_path(runs_dir: Path, run_id: str) -> Path:
    return runs_dir / run_id / JOURNAL_NAME


def resolve_journal(reference: str, runs_dir: Path) -> Path:
    """A journal file, a directory holding one, or a `run_id` under `runs_dir`."""
    path = Path(reference)
    if path.is_file():
        return path
    if path.is_dir() and (path / JOURNAL_NAME).is_file():
        return path / JOURNAL_NAME
    by_id = journal_path(runs_dir, reference)
    if by_id.is_file():
        return by_id
    msg = f"no journal found at {reference!r} (a journal.jsonl file, its directory or a run_id)"
    raise JournalError(msg)


def _header(line: dict[str, Any]) -> JournalHeader:
    if line.get("journal") != JOURNAL_VERSION:
        msg = f"unsupported journal version {line.get('journal')!r} (this one reads 1)"
        raise ValueError(msg)
    created = datetime.fromisoformat(str(line["created_at"]))
    return JournalHeader(
        run_id=str(line["run_id"]),
        created_at=created,
        suite=str(line["suite"]),
        config_hash=str(line["config_hash"]),
        dataset_hash=str(line["dataset_hash"]),
        mode=str(line["mode"]),
        baseline_run_id=line.get("baseline_run_id"),
        target_version=line.get("target_version"),
    )


def read_journal(path: Path) -> JournalState:
    """Parse a journal. A truncated last line is ignored; any other bad line is an error."""
    try:
        raw = path.read_bytes()
    except OSError as exc:
        msg = f"cannot read the journal {path}: {exc.strerror or exc}"
        raise JournalError(msg) from None
    lines = raw.split(b"\n")
    ends_clean = lines[-1] == b""  # the file ends with a newline
    if ends_clean:
        lines.pop()
    header: JournalHeader | None = None
    results: list[CaseResult] = []
    seconds = 0.0
    size = 0
    for index, text in enumerate(lines):
        last = index == len(lines) - 1
        try:
            line = json.loads(text)
            if not isinstance(line, dict):
                msg = "not an object"
                raise ValueError(msg)
            if header is None:
                header = _header(line)
            elif "segment_s" in line:
                seconds += float(line["segment_s"])
            else:
                results.append(CaseResult.model_validate(line["result"]))
        except (ValueError, KeyError, TypeError, ValidationError) as exc:
            if last and not ends_clean and header is not None:
                break  # cut in the middle of a write
            msg = f"{path} line {index + 1} is not valid: {exc}"
            raise JournalError(msg) from None
        size += len(text) + 1
    if header is None:
        msg = f"{path} has no header"
        raise JournalError(msg)
    size = min(size, len(raw))
    return JournalState(header=header, results=results, duration_s=seconds, size=size, path=path)


class JournalWriter:
    """Appends to a journal, flushing every line."""

    def __init__(
        self, path: Path, header: JournalHeader, *, resume_size: int | None = None
    ) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self._file: IO[str]
        if resume_size is None:
            self._file = path.open("w", encoding="utf-8")
            self._write(header.to_json())
        else:
            with path.open("r+b") as raw:  # drop a truncated last line
                raw.truncate(resume_size)
                if resume_size:
                    raw.seek(-1, os.SEEK_END)
                    missing_newline = raw.read(1) != b"\n"
                else:
                    missing_newline = False
            self._file = path.open("a", encoding="utf-8")
            if missing_newline:
                self._file.write("\n")

    def _write(self, line: dict[str, Any]) -> None:
        self._file.write(json.dumps(line, ensure_ascii=False, separators=(",", ":")) + "\n")
        self._file.flush()

    def add_result(self, result: CaseResult) -> None:
        self._write({"result": result.model_dump(mode="json")})

    def add_segment(self, seconds: float) -> None:
        self._write({"segment_s": max(0.0, seconds)})

    def close(self) -> None:
        self._file.close()


def remove_journal(path: Path) -> None:
    """Delete the journal and, when it is left empty, its directory."""
    path.unlink(missing_ok=True)
    with contextlib.suppress(OSError):  # the run directory holds the run.json, or more
        path.parent.rmdir()
