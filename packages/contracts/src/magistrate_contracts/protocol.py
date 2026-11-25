"""Messages exchanged between the runner and a target (CT-04, CT-05, PRD §7.3).

Both messages are written by machines and read by other versions, so unknown fields are
dropped (design D3): a newer side adding an optional field never breaks an older one.
"""

from enum import StrEnum
from typing import ClassVar, Literal

from pydantic import Field, JsonValue

from magistrate_contracts._base import (
    CaseId,
    FiniteNumber,
    HttpUrlStr,
    NonEmptyStr,
    NonNegativeInt,
    NonNegativeNumber,
    Traceparent,
    Ulid,
    WireModel,
)
from magistrate_contracts.case import RequestCase

__all__ = [
    "CaseError",
    "CaseOutcome",
    "CaseRequest",
    "ExecutionMode",
    "TraceContext",
    "TraceRef",
    "Usage",
]


class ExecutionMode(StrEnum):
    """How the target should run the case (RUN-06). Targets that do not support a mode run live."""

    LIVE = "live"
    REPLAY = "replay"
    HYBRID = "hybrid"
    FAKE = "fake"


class TraceRef(WireModel):
    """Pointer to the execution in the system that ran it (e.g. a Chronicle task)."""

    system: NonEmptyStr = Field(description="Name of the source system, e.g. `chronicle`.")
    id: NonEmptyStr = Field(description="Identifier of the execution in that system.")
    url: HttpUrlStr | None = Field(default=None, description="Link to inspect the execution.")


class TraceContext(WireModel):
    """W3C Trace Context propagated to the target (RUN-05)."""

    traceparent: Traceparent
    tracestate: str | None = None


class Usage(WireModel):
    """Usage reported by the target. A missing field means "not reported", never zero (RUN-04)."""

    input_tokens: NonNegativeInt | None = None
    output_tokens: NonNegativeInt | None = None
    cache_read_tokens: NonNegativeInt | None = None
    cache_write_tokens: NonNegativeInt | None = None
    cost_usd: NonNegativeNumber | None = None


class CaseError(WireModel):
    """The agent failed to complete the case. The case still counts as executed (CT-06)."""

    type: NonEmptyStr
    message: NonEmptyStr


class CaseRequest(WireModel):
    """What the runner sends to the target: stdin in the shell transport, body in HTTP."""

    SUPPORTED_SCHEMA_VERSIONS: ClassVar[tuple[int, ...] | None] = (1,)

    schema_version: Literal[1] = 1
    run_id: Ulid
    case: RequestCase
    mode: ExecutionMode = ExecutionMode.LIVE
    repetition: NonNegativeInt = 0
    trace_context: TraceContext | None = None
    baseline_trace_ref: TraceRef | None = Field(
        default=None,
        description="Trace of the same case in the baseline run, for `hybrid` replay (RUN-11).",
    )


class CaseOutcome(WireModel):
    """What the target returns: stdout in the shell transport, response body in HTTP."""

    SUPPORTED_SCHEMA_VERSIONS: ClassVar[tuple[int, ...] | None] = (1,)

    schema_version: Literal[1] = 1
    case_id: CaseId | None = Field(
        default=None, description="When present, must equal the `case.id` of the request."
    )
    output: JsonValue = None
    usage: Usage = Field(default_factory=Usage)
    measurements: dict[str, FiniteNumber] = Field(
        default_factory=dict,
        description="Raw numeric measurements (e.g. `tests_passed`, `reviewer_score`).",
    )
    trace_ref: TraceRef | None = None
    error: CaseError | None = None
