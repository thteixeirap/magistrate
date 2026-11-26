"""The recordings file of a judge metric (JDG-04, llm-judge D8).

JSONL, one line per call answered in `live`, keyed by the request hash. Reading keeps the last
line of each hash, so recording again in `live` updates an answer without deleting anything.
The raw verdict is stored (valid or not): `replay` runs it through the same validation and
reproduces the same score or the same scoring error. Provider errors are never recorded.

Appends are serialized by a lock and flushed line by line; two processes appending to the same
file at once are not supported.
"""

import asyncio
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, JsonValue, ValidationError

from magistrate.metrics.base import MetricParamError

__all__ = ["Recording", "RecordingStore"]


class Recording(BaseModel):
    """One recorded answer. Unknown fields are ignored, for files written by later versions."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    request_hash: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    provider: str
    model: str | None = None
    prompt_version: int
    verdict: JsonValue = None
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    recorded_at: str | None = None


@dataclass
class RecordingStore:
    path: Path
    """Absolute."""
    shown: str
    """As written in the config (or the default), for messages."""

    def __post_init__(self) -> None:
        self._by_hash: dict[str, Recording] = {}
        self._lock = asyncio.Lock()

    def load(self, *, required: bool) -> None:
        """Read the file into memory; raises `MetricParamError` when it cannot be used."""
        if not self.path.exists():
            if required:
                msg = f"recordings file {self.shown} not found; record it with judge.mode: live"
                raise MetricParamError("recordings", msg)
            return
        try:
            lines = self.path.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError) as exc:
            raise MetricParamError("recordings", f"cannot read {self.shown}: {exc}") from None
        for number, line in enumerate(lines, start=1):
            if not line.strip():
                continue
            try:
                recording = Recording.model_validate_json(line)
            except ValidationError as exc:
                first = exc.errors(include_url=False)[0]
                where = ".".join(map(str, first["loc"]))
                detail = f"{where}: {first['msg']}" if where else str(first["msg"])
                msg = f"{self.shown}:{number}: invalid recording: {detail}"
                raise MetricParamError("recordings", msg) from None
            self._by_hash[recording.request_hash] = recording

    def get(self, request_hash: str) -> Recording | None:
        return self._by_hash.get(request_hash)

    def __len__(self) -> int:
        return len(self._by_hash)

    async def append(self, recording: Recording) -> None:
        if recording.recorded_at is None:
            now = datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
            recording = recording.model_copy(update={"recorded_at": now})
        line = json.dumps(recording.model_dump(mode="json"), ensure_ascii=False, sort_keys=True)
        async with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as file:
                file.write(line + "\n")
                file.flush()
            self._by_hash[recording.request_hash] = recording
