"""Reference trace resolver and run importer for the Chronicle (PRD §7.2, ADR-0018).

What the Chronicle implements in its own `evals/` package: it reads the events of a task and
turns them into a `Trajectory`, and it lists the recorded tasks as `RecordedExecution`s. They
need `magistrate-contracts` only. Both are registered by entry point under the `example.chronicle`
kind (see `examples/chronicle/pyproject.toml`). The store is the local one of `store.py`.
"""

import json
from collections.abc import Mapping
from pathlib import Path

from pydantic import JsonValue

from fake_chronicle.agent import TIME_TRAVEL_URL
from magistrate_contracts import (
    PluginContext,
    PluginParamError,
    RecordedExecution,
    TraceRef,
    Trajectory,
    TrajectoryStep,
)

__all__ = ["IMPORTER", "RESOLVER", "ChronicleImporter", "ChronicleResolver"]

STATUSES = ("completed", "failed")


def _store(params: Mapping[str, JsonValue], context: PluginContext, allowed: set[str]) -> Path:
    for key in params:
        if key not in allowed:
            raise PluginParamError(key, "unknown parameter")
    raw = params.get("store")
    if raw is None:
        raise PluginParamError("store", "missing required parameter")
    if not isinstance(raw, str) or not raw:
        raise PluginParamError("store", "must be a non-empty string")
    path = Path(raw)
    if path.is_absolute() or ".." in path.parts:
        raise PluginParamError("store", f"{raw!r} must be a relative path inside the root")
    return context.root / path


def _event_step(event: Mapping[str, JsonValue]) -> TrajectoryStep:
    kind = event.get("type")
    raw = event.get("payload")
    payload = dict(raw) if isinstance(raw, dict) else {}
    if kind == "LlmCallCompleted":
        return TrajectoryStep(
            kind="llm_call",
            name=str(payload.get("model") or "llm"),
            input={"iteration": payload.get("iteration"), "tokens": payload.get("input_tokens")},
            output={"tokens": payload.get("output_tokens")},
        )
    if kind == "ToolCalled":
        return TrajectoryStep(
            kind="tool_call",
            name=str(payload.get("tool") or "tool"),
            input={"iteration": payload.get("iteration")},
            output={"passed": payload.get("passed")},
        )
    return TrajectoryStep(kind="event", name=str(kind), output=payload)


class ChronicleResolver:
    """`trace_ref.id` is the task id; its events become the steps."""

    def __init__(self, store: Path) -> None:
        self._store = store

    def resolve(self, trace_ref: TraceRef, /) -> Trajectory:
        task = trace_ref.id
        if not task or "/" in task or "\\" in task or task in {".", ".."}:
            msg = f"task id {task!r} is not a file name"
            raise ValueError(msg)
        path = self._store / f"{task}.json"
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except OSError as exc:
            msg = f"no events recorded for task {task} ({path}): {exc.strerror or exc}"
            raise LookupError(msg) from None
        events = document.get("events", []) if isinstance(document, dict) else []
        steps = [_event_step(event) for event in events if isinstance(event, dict)]
        return Trajectory(trace_ref=trace_ref, steps=steps)


class ChronicleImporter:
    """One `RecordedExecution` per recorded task, optionally only those with `status`."""

    def __init__(self, store: Path, status: str | None) -> None:
        self._store = store
        self._status = status

    def executions(self) -> list[RecordedExecution]:
        found = []
        for path in sorted(self._store.glob("*.json")):
            document = json.loads(path.read_text(encoding="utf-8"))
            if self._status is not None and document.get("status") != self._status:
                continue
            task_id = str(document["task_id"])
            case_id = f"{document['case_id']}-{task_id.removeprefix('task_')[:8]}"
            found.append(
                RecordedExecution(
                    trace_ref=TraceRef(
                        system="chronicle", id=task_id, url=TIME_TRAVEL_URL + task_id
                    ),
                    case_id=case_id,
                    input=document["input"],
                    output=document.get("output"),
                    metadata={"chronicle_status": document.get("status")},
                )
            )
        return found


class _ResolverPlugin:
    def build(
        self, params: Mapping[str, JsonValue], context: PluginContext, /
    ) -> ChronicleResolver:
        return ChronicleResolver(_store(params, context, {"store"}))


class _ImporterPlugin:
    def build(
        self, params: Mapping[str, JsonValue], context: PluginContext, /
    ) -> ChronicleImporter:
        store = _store(params, context, {"store", "status"})
        status = params.get("status")
        if status is not None and status not in STATUSES:
            raise PluginParamError("status", f"must be one of {', '.join(STATUSES)}")
        if not store.is_dir():
            raise PluginParamError("store", f"{store} is not a directory")
        return ChronicleImporter(store, str(status) if status is not None else None)


RESOLVER = _ResolverPlugin()
IMPORTER = _ImporterPlugin()
