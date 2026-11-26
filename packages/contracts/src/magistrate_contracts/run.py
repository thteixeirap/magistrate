"""Run artifact: the immutable `run.json` (PRD §8).

Written by Magistrate and read back by other versions (a baseline from `main`, the Postgres
projection), so unknown fields are dropped (design D3). It is never rewritten.
"""

from importlib.metadata import version
from typing import Annotated, ClassVar, Literal, Self

from pydantic import Field, model_validator

from magistrate_contracts._base import (
    CaseId,
    Direction,
    FiniteNumber,
    MetricType,
    NonEmptyStr,
    NonNegativeInt,
    NonNegativeNumber,
    PositiveInt,
    Sha256,
    StrictBool,
    Ulid,
    UtcDatetime,
    WireModel,
)
from magistrate_contracts.protocol import CaseOutcome, ExecutionMode

__all__ = [
    "Aggregate",
    "CaseResult",
    "ConfidenceInterval",
    "GitInfo",
    "InfraError",
    "InfraErrorKind",
    "MetricDefinition",
    "RunArtifact",
    "Totals",
]

InfraErrorKind = Literal["infra_failure", "timeout", "protocol_violation"]

UnitInterval = Annotated[float, Field(strict=True, ge=0, le=1)]


def _installed_contracts_version() -> str:
    return version("magistrate-contracts")


class GitInfo(WireModel):
    commit: NonEmptyStr | None = None
    branch: NonEmptyStr | None = None
    pr: PositiveInt | None = None


class InfraError(WireModel):
    """The target never produced an outcome (e.g. retries exhausted on a non-zero exit)."""

    detail: NonEmptyStr
    attempts: PositiveInt = 1
    kind: InfraErrorKind | None = Field(
        default=None,
        description=(
            "What failed on the last attempt; absent in runs written before contracts 0.3.0."
        ),
    )


class CaseResult(WireModel):
    case_id: CaseId
    repetition: NonNegativeInt
    outcome: CaseOutcome | None = Field(
        description="`null` when the target produced no outcome; see `infra_error`."
    )
    scores: dict[str, FiniteNumber | None] = Field(
        default_factory=dict, description="By metric name; `null` when not computed."
    )
    score_errors: dict[str, NonEmptyStr] = Field(
        default_factory=dict,
        description="By metric name: why the score is `null` when the scorer failed.",
    )
    latency_ms: NonNegativeNumber
    infra_error: InfraError | None = None


class MetricDefinition(WireModel):
    """A metric as resolved for the run: the config overrides on top of the `kind` defaults."""

    kind: NonEmptyStr
    type: MetricType
    direction: Direction
    critical: StrictBool = False


class ConfidenceInterval(WireModel):
    """Rule checked by the model only (JSON Schema cannot express it): `low <= high`."""

    low: FiniteNumber
    high: FiniteNumber
    level: Annotated[float, Field(strict=True, gt=0, lt=1)]

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.low > self.high:
            msg = f"confidence interval low ({self.low}) is greater than high ({self.high})"
            raise ValueError(msg)
        return self


class Aggregate(WireModel):
    n: NonNegativeInt
    mean: FiniteNumber | None = None
    ci: ConfidenceInterval | None = None


class Totals(WireModel):
    cost_usd: NonNegativeNumber
    duration_s: NonNegativeNumber
    error_rate: UnitInterval


class RunArtifact(WireModel):
    """The immutable result of one run.

    Rules checked by the model only (JSON Schema cannot express them): each
    (`case_id`, `repetition`) pair appears once in `cases`; every `ci` has `low <= high`.
    """

    SUPPORTED_SCHEMA_VERSIONS: ClassVar[tuple[int, ...] | None] = (1,)

    schema_version: Literal[1] = 1
    run_id: Ulid
    created_at: UtcDatetime
    derived_from: Ulid | None = Field(default=None, description="Source run of a rescore.")
    git: GitInfo | None = None
    suite: CaseId
    mode: ExecutionMode
    config_hash: Sha256
    dataset_hash: Sha256
    target_version: NonEmptyStr | None = None
    contracts_version: NonEmptyStr = Field(
        default_factory=_installed_contracts_version,
        description="Version of magistrate-contracts that wrote this artifact.",
    )
    metrics: dict[str, MetricDefinition] = Field(
        default_factory=dict,
        description="Resolved definition of each metric; empty in runs before contracts 0.4.0.",
    )
    cases: list[CaseResult]
    aggregates: dict[str, Aggregate] = Field(default_factory=dict)
    totals: Totals

    @model_validator(mode="after")
    def _case_repetitions_are_unique(self) -> Self:
        seen: set[tuple[str, int]] = set()
        for result in self.cases:
            key = (result.case_id, result.repetition)
            if key in seen:
                msg = f"repeated case {result.case_id!r} repetition {result.repetition}"
                raise ValueError(msg)
            seen.add(key)
        return self
