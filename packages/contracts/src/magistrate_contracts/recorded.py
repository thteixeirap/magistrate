"""An execution recorded in an external system, to import as a regression case (DS-07)."""

from typing import ClassVar, Literal

from pydantic import Field, JsonValue

from magistrate_contracts._base import CaseId, JsonObject, Tags, WireModel
from magistrate_contracts.protocol import TraceRef

__all__ = ["RecordedExecution"]


class RecordedExecution(WireModel):
    """What an importer plugin returns for each execution; the core turns it into a case."""

    SUPPORTED_SCHEMA_VERSIONS: ClassVar[tuple[int, ...] | None] = (1,)

    schema_version: Literal[1] = 1
    trace_ref: TraceRef
    case_id: CaseId | None = Field(
        default=None, description="Suggested case id; derived from `trace_ref` when omitted."
    )
    input: JsonObject = Field(description="What the system received.")
    output: JsonValue = None
    expected: JsonValue = None
    tags: Tags = Field(default_factory=list)
    metadata: JsonObject = Field(default_factory=dict)
