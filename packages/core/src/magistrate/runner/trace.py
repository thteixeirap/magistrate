"""W3C Trace Context propagated to the target (RUN-05, ADR-0010).

One `trace_id` per run, one span (`parent-id`) per attempt. When the runner itself runs under a
valid `TRACEPARENT` (e.g. an instrumented CI job), the run joins that trace: it keeps its
`trace_id`, its flags and its `TRACESTATE`. Ids come from `secrets`; the generator is injectable
so that tests can pin them.
"""

import re
import secrets
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Self

from magistrate_contracts import TraceContext

__all__ = ["IdBytes", "RunTrace", "parse_traceparent", "parse_tracestate"]

IdBytes = Callable[[int], bytes]
"""`n -> n random bytes`; `secrets.token_bytes` by default."""

_VERSION = "00"
_SAMPLED = "01"
# The first four fields of any version; version 00 has exactly these, a later version may append
# `-...` fields (read as 00, as the W3C spec asks). Version ff is forbidden.
_TRACEPARENT = re.compile(r"^([0-9a-f]{2})-([0-9a-f]{32})-([0-9a-f]{16})-([0-9a-f]{2})(-[^\s]*)?$")
_ZERO_TRACE = "0" * 32
_ZERO_SPAN = "0" * 16
# W3C tracestate: printable ASCII only (it goes into an HTTP header), at most 512 characters.
_TRACESTATE = re.compile(r"^[\x20-\x7e]{1,512}$")


def parse_traceparent(value: str | None) -> tuple[str, str, str] | None:
    """`(trace_id, parent_id, flags)` of a valid `traceparent`, else `None`."""
    if value is None:
        return None
    match = _TRACEPARENT.match(value.strip())
    if match is None:
        return None
    version, trace_id, parent_id, flags, rest = match.groups()
    if version == "ff" or (version == _VERSION and rest is not None):
        return None
    if trace_id == _ZERO_TRACE or parent_id == _ZERO_SPAN:
        return None
    return trace_id, parent_id, flags


def parse_tracestate(value: str | None) -> str | None:
    """`value` when it can be forwarded as a `tracestate` header, else `None`."""
    if value is None or _TRACESTATE.match(value.strip()) is None:
        return None
    return value.strip()


def _nonzero_hex(id_bytes: IdBytes, size: int) -> str:
    while True:
        value = id_bytes(size).hex()
        if value.strip("0"):
            return value


@dataclass(slots=True)
class RunTrace:
    """The trace of one run; `new_context()` opens the span of one attempt."""

    trace_id: str
    flags: str = _SAMPLED
    tracestate: str | None = None
    id_bytes: IdBytes = secrets.token_bytes
    _spans: set[str] = field(default_factory=set, repr=False)
    _inherited_span: str | None = field(default=None, repr=False)

    @classmethod
    def start(cls, environ: Mapping[str, str], id_bytes: IdBytes = secrets.token_bytes) -> Self:
        """Join the trace of `TRACEPARENT` in `environ` when valid, else start a new one."""
        parsed = parse_traceparent(environ.get("TRACEPARENT"))
        if parsed is None:
            return cls(trace_id=_nonzero_hex(id_bytes, 16), id_bytes=id_bytes)
        trace_id, parent_id, flags = parsed
        tracestate = parse_tracestate(environ.get("TRACESTATE"))
        return cls(
            trace_id=trace_id,
            flags=flags,
            tracestate=tracestate,
            id_bytes=id_bytes,
            _inherited_span=parent_id,
        )

    def new_context(self) -> TraceContext:
        """A context with a span id never used before in this run (nor the inherited parent)."""
        while True:
            span = _nonzero_hex(self.id_bytes, 8)
            if span not in self._spans and span != self._inherited_span:
                break
        self._spans.add(span)
        traceparent = f"{_VERSION}-{self.trace_id}-{span}-{self.flags}"
        return TraceContext(traceparent=traceparent, tracestate=self.tracestate)
