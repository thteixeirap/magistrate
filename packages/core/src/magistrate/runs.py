"""Writing and reading the immutable `run.json` (RPT-01, ADR-0008)."""

import os
import stat
import tempfile
from pathlib import Path

from pydantic import ValidationError

from magistrate_contracts import RunArtifact

__all__ = ["DEFAULT_RUNS_DIR", "RunNotFoundError", "load_run", "resolve_run", "write_run"]

DEFAULT_RUNS_DIR = Path(".magistrate") / "runs"

_READ_ONLY = stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH


class RunNotFoundError(ValueError):
    """A run reference that does not lead to a readable, valid `run.json`."""


def write_run(path: Path, artifact: RunArtifact) -> None:
    """Write `path` atomically, never replacing an existing file, then make it read-only.

    Raises `FileExistsError` when `path` exists, even if it appeared during the write.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    # unique per call: threads of one process (and processes) never share a temporary file
    descriptor, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(artifact.model_dump_json(indent=2) + "\n")
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    temporary.chmod(_READ_ONLY)  # the link shares the inode: the final file is read-only
    try:
        os.link(temporary, path)  # fails if `path` exists: no clobbering, even in a race
    except BaseException:
        temporary.chmod(stat.S_IRUSR | stat.S_IWUSR)  # Windows cannot unlink a read-only file
        temporary.unlink()
        raise
    temporary.unlink()


def resolve_run(reference: str, runs_dir: Path = DEFAULT_RUNS_DIR) -> Path:
    """A `run.json` path, a directory holding one, or a `run_id` under `.magistrate/runs`."""
    path = Path(reference)
    if path.is_file():
        return path
    if path.is_dir() and (path / "run.json").is_file():
        return path / "run.json"
    by_id = runs_dir / reference / "run.json"
    if by_id.is_file():
        return by_id
    msg = f"no run found at {reference!r} (a run.json file, its directory or a run_id)"
    raise RunNotFoundError(msg)


def load_run(reference: str, runs_dir: Path = DEFAULT_RUNS_DIR) -> RunArtifact:
    """Resolve `reference` and validate the file as a `RunArtifact`."""
    path = resolve_run(reference, runs_dir)
    try:
        data = path.read_bytes()
    except OSError as exc:
        msg = f"cannot read {path}: {exc.strerror or exc}"
        raise RunNotFoundError(msg) from None
    try:
        return RunArtifact.model_validate_json(data)
    except ValidationError as exc:
        msg = f"{path} is not a valid run.json: {exc.error_count()} problem(s)\n{exc}"
        raise RunNotFoundError(msg) from None
