"""The trajectory of one execution: the steps a system took (RSC-03).

Generic on purpose: no concept of any source system. A resolver plugin builds it from whatever
the system recorded (Chronicle events, spans); the judge and metric plugins read it.
"""

from typing import ClassVar, Literal

from pydantic import Field, JsonValue

from magistrate_contracts._base import JsonObject, NonEmptyStr, WireModel
from magistrate_contracts.protocol import TraceRef

__all__ = ["Trajectory", "TrajectoryStep"]


class TrajectoryStep(WireModel):
    """One thing the system did: a model call, a tool call, a message."""

    kind: NonEmptyStr = Field(description="Kind of step, e.g. `llm_call`, `tool_call`, `message`.")
    name: NonEmptyStr | None = Field(default=None, description="Tool, model or event name.")
    input: JsonValue = None
    output: JsonValue = None
    metadata: JsonObject = Field(default_factory=dict)


class Trajectory(WireModel):
    """The ordered steps of the execution that `trace_ref` points to."""

    SUPPORTED_SCHEMA_VERSIONS: ClassVar[tuple[int, ...] | None] = (1,)

    schema_version: Literal[1] = 1
    trace_ref: TraceRef
    steps: list[TrajectoryStep]
