"""The scorer port and the metric plugin protocol (design D2, ADR-0005).

A metric works in two steps: `MetricPlugin.build` validates and prepares its parameters once,
before the first case (a regex is compiled, a JSON Schema checked); the `Scorer` it returns is
then called once per (case, repetition) pair. Built-in metrics, third-party plugins and the
LLM judge all enter the run through this same port.
"""

from collections.abc import Awaitable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from pydantic import BaseModel, ConfigDict

from magistrate_contracts import (
    Case,
    CaseOutcome,
    Direction,
    JudgeCall,
    MetricType,
    TraceRef,
    Trajectory,
)

__all__ = [
    "BuildContext",
    "MetricParamError",
    "MetricParams",
    "MetricPlugin",
    "Sample",
    "ScoreValue",
    "Scored",
    "Scorer",
    "TrajectoryLookup",
]


@dataclass(frozen=True, slots=True)
class Scored:
    """A score with what explains it: a rationale and, for an LLM judge, the call behind it.

    `value` follows the same rules as a plain score. The rest is written to the pair's
    `score_details` when the value is accepted.
    """

    value: float | bool | None
    rationale: str | None = None
    judge: JudgeCall | None = None


ScoreValue = float | bool | None | Scored
"""What a scorer returns: a number (`int` included), a boolean (1 or 0), `None` (no score), or
a `Scored` with a rationale."""


@dataclass(frozen=True, slots=True)
class Sample:
    """The result of one pair, as a scorer sees it.

    `outcome` is never `None`: pairs that ended in an infrastructure error get a `None` score in
    every metric without reaching a scorer. `latency_ms` is the duration of the last attempt.
    """

    case: Case
    outcome: CaseOutcome
    latency_ms: float
    repetition: int


class TrajectoryLookup(Protocol):
    """Fetches the trajectory of a `trace_ref` (RSC-03): at most once per reference per run."""

    async def resolve(self, trace_ref: TraceRef, /) -> Trajectory:
        """The trajectory, or raises with the reason it cannot be fetched."""
        ...


@dataclass(frozen=True, slots=True)
class BuildContext:
    """What `build` may need besides the parameters."""

    root: Path
    """The directory of the suite config, already resolved: relative files are read from it."""
    name: str
    """The metric `name` in the suite."""
    metric_type: MetricType | None = None
    """The resolved type (config override or the `kind` default); set by the resolver."""
    environ: Mapping[str, str] | None = None
    """The run's environment (API keys, base URLs); `None` means the process environment."""
    trace_resolver: TrajectoryLookup | None = None
    """Fetches trajectories by `trace_ref`; `None` when the suite has no `trace_resolvers`."""


class MetricParamError(Exception):
    """A parameter that validates but cannot be used (a regex that does not compile)."""

    def __init__(self, param: str | None, message: str) -> None:
        super().__init__(message)
        self.param = param
        self.message = message


class MetricParams(BaseModel):
    """Base for parameter models: unknown parameters and type coercions are errors."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class Scorer(Protocol):
    """Scores one pair. May return the score or an awaitable of it (e.g. an LLM judge)."""

    def score(self, sample: Sample, /) -> ScoreValue | Awaitable[ScoreValue]: ...


class MetricPlugin(Protocol):
    """What a `kind` registered under the `magistrate.metrics` entry point group must provide."""

    @property
    def types(self) -> frozenset[MetricType]:
        """Types the metric accepts; contains `default_type`."""
        ...

    @property
    def default_type(self) -> MetricType: ...

    @property
    def default_direction(self) -> Direction: ...

    @property
    def params(self) -> type[BaseModel] | None:
        """The model that validates the parameters; `None` when the metric takes none."""
        ...

    def build(self, params: BaseModel | None, context: BuildContext, /) -> Scorer:
        """Prepare a scorer; raises `MetricParamError` for parameters that cannot be used."""
        ...
