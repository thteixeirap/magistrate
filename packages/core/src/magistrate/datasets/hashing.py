"""The `dataset_hash`, algorithm v1 (design D3 and D5, ADR-0003).

Changing anything here (the prefix, the canonical JSON, the order, the ignored entries or the
digest layouts) is a new version of the algorithm: it invalidates every baseline, so it needs a
`v2` prefix, an ADR update and a new value in the known-hash test, in the same pull request.
"""

import hashlib
import json
import os
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

from pydantic import JsonValue

from magistrate_contracts import Case

__all__ = [
    "HASH_PREFIX",
    "IGNORED_DIRECTORIES",
    "IGNORED_FILE_NAMES",
    "IGNORED_FILE_SUFFIXES",
    "Digest",
    "UnsupportedEntryError",
    "canonical_json",
    "dataset_hash",
    "digest_path",
]

HASH_PREFIX = b"magistrate-dataset-hash:v1\n"

IGNORED_DIRECTORIES = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        ".hypothesis",
        ".venv",
        "node_modules",
    }
)
IGNORED_FILE_NAMES = frozenset({".DS_Store"})
IGNORED_FILE_SUFFIXES = (".pyc",)

_CHUNK = 1 << 20


class UnsupportedEntryError(ValueError):
    """An entry that is neither a file, a directory nor a symbolic link (a FIFO, a socket)."""


@dataclass(frozen=True, slots=True)
class Digest:
    """The digest of a referenced path and how many files (or links) went into it."""

    value: str
    files: int


def canonical_json(value: JsonValue) -> bytes:
    """Sorted keys, no whitespace, UTF-8, finite numbers only: one byte string per value."""
    text = json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )
    return text.encode("utf-8")


def _hex(hasher: "hashlib._Hash") -> str:
    return "sha256:" + hasher.hexdigest()


def _file_digest(path: Path) -> str:
    hasher = hashlib.sha256(b"file\0")
    with path.open("rb") as stream:
        while chunk := stream.read(_CHUNK):
            hasher.update(chunk)
    return _hex(hasher)


def _link_digest(path: Path) -> str:
    return _hex(hashlib.sha256(b"link\0" + os.fsencode(os.readlink(path))))


def _is_ignored_file(name: str) -> bool:
    return name in IGNORED_FILE_NAMES or name.endswith(IGNORED_FILE_SUFFIXES)


def _tree_entries(root: Path, directory: Path) -> Iterable[tuple[str, str, str]]:
    """`(kind, relative POSIX path, digest)` of every file and link below `directory`."""
    with os.scandir(directory) as entries:
        for entry in entries:
            path = Path(entry.path)
            relative = path.relative_to(root).as_posix()
            if entry.is_symlink():
                yield "link", relative, _link_digest(path)
            elif entry.is_dir(follow_symlinks=False):
                if entry.name not in IGNORED_DIRECTORIES:
                    yield from _tree_entries(root, path)
            elif entry.is_file(follow_symlinks=False):
                if not _is_ignored_file(entry.name):
                    yield "file", relative, _file_digest(path)
            else:
                msg = f"unsupported file type: {path}"
                raise UnsupportedEntryError(msg)


def _path_bytes(relative: str) -> bytes:
    # `surrogateescape` keeps file names that are not valid UTF-8 (possible on Linux) hashable.
    return relative.encode("utf-8", "surrogateescape")


def digest_path(path: Path) -> Digest:
    """Digest of a file, or of a directory tree (ignored entries left out, links not followed)."""
    if not path.is_dir():
        return Digest(_file_digest(path), files=1)
    entries = sorted(_tree_entries(path, path), key=lambda entry: _path_bytes(entry[1]))
    hasher = hashlib.sha256(b"tree\0")
    for kind, relative, digest in entries:
        hasher.update(
            kind.encode() + b"\0" + _path_bytes(relative) + b"\0" + digest.encode() + b"\n"
        )
    return Digest(_hex(hasher), files=len(entries))


def dataset_hash(cases: Iterable[Case], refs: Mapping[str, str]) -> str:
    """Hash of the cases (by id order) and of the referenced paths (relative POSIX -> digest)."""
    hasher = hashlib.sha256(HASH_PREFIX)
    for case in sorted(cases, key=lambda case: case.id):
        hasher.update(canonical_json(case.model_dump(mode="json")) + b"\n")
    hasher.update(b"refs\n")
    for relative in sorted(refs, key=_path_bytes):
        hasher.update(_path_bytes(relative) + b"\0" + refs[relative].encode() + b"\n")
    return _hex(hasher)
