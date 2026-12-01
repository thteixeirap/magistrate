"""Response cache: one `CaseOutcome` per (target, version, case, mode, repetition) (RUN-09).

Entries are JSON files, `<dir>/<2 hex>/<hash>.json`, written atomically: inspectable, and safe to
read from another machine (no pickle, ADR-0012 D2). Only an outcome is stored, never an
infrastructure failure. An unreadable entry counts as absent and is overwritten by the next
`put`. The key never carries the value of an interpolated environment variable.
"""

import hashlib
import json
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from pydantic import JsonValue, ValidationError

from magistrate.datasets import Suite
from magistrate.datasets.hashing import canonical_json
from magistrate.runner.artifact import config_data
from magistrate_contracts import CaseOutcome, CaseRequest

__all__ = [
    "CACHE_FORMAT",
    "DEFAULT_CACHE_DIR",
    "CacheEntry",
    "CacheSettings",
    "FileResponseCache",
    "ResponseCache",
    "cache_key",
]

CACHE_FORMAT = 1
DEFAULT_CACHE_DIR = Path(".magistrate") / "cache"


@dataclass(frozen=True, slots=True)
class CacheEntry:
    outcome: CaseOutcome
    latency_ms: float


class ResponseCache(Protocol):
    """Where outcomes are kept; a server-mode adapter (Redis) can replace the files."""

    def get(self, key: str) -> CacheEntry | None: ...

    def put(self, key: str, entry: CacheEntry) -> None: ...


def cache_key(
    *,
    target: JsonValue,
    target_version: str,
    case: JsonValue,
    refs: JsonValue,
    mode: str,
    repetition: int,
    baseline_trace_ref: JsonValue,
) -> str:
    """SHA-256 of the canonical JSON of everything that decides the answer of the target."""
    data: JsonValue = {
        "format": CACHE_FORMAT,
        "target": target,
        "target_version": target_version,
        "case": case,
        "refs": refs,
        "mode": mode,
        "repetition": repetition,
        "baseline_trace_ref": baseline_trace_ref,
    }
    return hashlib.sha256(canonical_json(data)).hexdigest()


class FileResponseCache:
    def __init__(self, directory: Path) -> None:
        self.directory = directory

    def _path(self, key: str) -> Path:
        return self.directory / key[:2] / f"{key}.json"

    def get(self, key: str) -> CacheEntry | None:
        try:
            data = json.loads(self._path(key).read_bytes())
            if data["cache"] != CACHE_FORMAT:
                return None
            return CacheEntry(
                outcome=CaseOutcome.model_validate(data["outcome"]),
                latency_ms=float(data["latency_ms"]),
            )
        except (OSError, ValueError, KeyError, TypeError, ValidationError):
            return None

    def put(self, key: str, entry: CacheEntry) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        document = {
            "cache": CACHE_FORMAT,
            "outcome": entry.outcome.model_dump(mode="json"),
            "latency_ms": entry.latency_ms,
        }
        temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
        temporary.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
        os.replace(temporary, path)


@dataclass(frozen=True, slots=True)
class CacheSettings:
    """A cache bound to one run: what, besides the request, goes into every key."""

    cache: ResponseCache
    target: JsonValue
    target_version: str
    refs: Mapping[str, JsonValue]
    """By case id: `[field, path, digest]` of each `dataset.refs` entry of the case."""
    warned: list[bool] = field(default_factory=list, compare=False)
    """Filled by the first disk failure, so the warning about it is given once per run."""

    @classmethod
    def for_suite(cls, cache: ResponseCache, suite: Suite, target_version: str) -> "CacheSettings":
        refs: dict[str, list[list[str]]] = {}
        for ref in suite.dataset.refs:
            refs.setdefault(ref.case_id, []).append([ref.field, ref.path, ref.digest])
        return cls(
            cache=cache,
            target=config_data(suite.config)["target"],
            target_version=target_version,
            refs={case_id: sorted(entries) for case_id, entries in refs.items()},  # type: ignore[misc]
        )

    def key(self, request: CaseRequest) -> str:
        return cache_key(
            target=self.target,
            target_version=self.target_version,
            case=request.case.model_dump(mode="json"),
            refs=self.refs.get(request.case.id, []),
            mode=request.mode.value,
            repetition=request.repetition,
            baseline_trace_ref=(
                request.baseline_trace_ref.model_dump(mode="json")
                if request.baseline_trace_ref is not None
                else None
            ),
        )
