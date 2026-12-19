"""Suite configuration: the parsed `magistrate.yaml` (PRD §8).

Written by people, so unknown fields are errors (design D3), except inside a metric: the
parameters of each metric kind belong to its plugin and are validated there (NFR-04).
Loading the YAML and resolving paths is the dataset loader's job (`magistrate.datasets`); this
module only validates data.
"""

from typing import Annotated, ClassVar, Literal, Self

from pydantic import AfterValidator, ConfigDict, Field, model_validator

from magistrate_contracts._base import (
    CaseId,
    ContractModel,
    Direction,
    FieldPaths,
    HttpUrlStr,
    JsonObject,
    MetricType,
    NonEmptyStr,
    NonNegativeInt,
    NonNegativeNumber,
    PositiveInt,
    PositiveNumber,
    StrictBool,
    StrictInt,
    require_unique,
)
from magistrate_contracts.protocol import ExecutionMode

__all__ = [
    "DatasetConfig",
    "GateConfig",
    "HttpTarget",
    "MetricConfig",
    "PythonTarget",
    "RunConfig",
    "SampleConfig",
    "ShellTarget",
    "StatsConfig",
    "SuiteConfig",
    "TargetConfig",
    "TraceResolverConfig",
]

PythonEntrypoint = Annotated[
    str,
    Field(
        pattern=r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)*:[A-Za-z_][A-Za-z0-9_]*$",
        description="`module.path:attribute`.",
    ),
]


ExecutionModes = Annotated[
    list[ExecutionMode],
    AfterValidator(require_unique),
    Field(json_schema_extra={"uniqueItems": True}),
]


class _Target(ContractModel):
    mode: ExecutionMode = Field(
        default=ExecutionMode.LIVE,
        description="Mode requested when the run does not ask for another one (RUN-06).",
    )
    modes: ExecutionModes = Field(
        default_factory=list,
        description=(
            "Modes the target supports besides `live` and `mode`; a run that asks for any "
            "other mode runs `live` (RUN-06). Since contracts 0.6.0."
        ),
    )

    def supports(self, mode: ExecutionMode) -> bool:
        """Whether the target declared `mode` (`live` and `self.mode` always count)."""
        return mode in {ExecutionMode.LIVE, self.mode, *self.modes}


class PythonTarget(_Target):
    """An in-process async function."""

    kind: Literal["python"]
    entrypoint: PythonEntrypoint


class ShellTarget(_Target):
    """A command speaking the shell transport: `CaseRequest` on stdin, `CaseOutcome` on stdout."""

    kind: Literal["shell"]
    command: list[NonEmptyStr] = Field(min_length=1)
    cwd: NonEmptyStr | None = None
    env: dict[str, str] = Field(default_factory=dict)


class HttpTarget(_Target):
    """A server exposing `POST /v1/cases:run`."""

    kind: Literal["http"]
    url: HttpUrlStr = Field(description="Base URL; the runner appends `/v1/cases:run`.")
    headers: dict[str, str] = Field(default_factory=dict)


TargetConfig = Annotated[PythonTarget | ShellTarget | HttpTarget, Field(discriminator="kind")]


class SampleConfig(ContractModel):
    strategy: Literal["random", "stratified"]
    by: NonEmptyStr | None = Field(default=None, description="Field to stratify by, e.g. `tags`.")
    n: PositiveInt


class DatasetConfig(ContractModel):
    path: NonEmptyStr = Field(description="Relative to the config file.")
    sample: SampleConfig | None = None
    refs: FieldPaths = Field(
        default_factory=list,
        description=(
            "Case fields whose values are paths to external files or directories, relative to "
            "the config file; their content is part of the dataset hash (DS-04)."
        ),
    )


class RunConfig(ContractModel):
    """Execution policy. The per-case timeout lives only here (design D5)."""

    concurrency: PositiveInt = 4
    repetitions: PositiveInt = 1
    timeout_s: PositiveNumber = Field(default=60, description="Per-case timeout, in seconds.")
    max_cost_usd: PositiveNumber | None = None
    retries: NonNegativeInt = Field(
        default=2, description="Extra attempts after an infrastructure failure (RUN-07)."
    )
    rate_limit_per_s: PositiveNumber | None = Field(
        default=None,
        description="Maximum attempts started per second, retries included (RUN-02).",
    )


class MetricConfig(ContractModel):
    """A scorer. Fields beyond these five are the parameters of its `kind` (e.g. `rubric`).

    `type` and `direction` stay `None` when omitted: the defaults belong to the `kind`.
    """

    model_config = ConfigDict(extra="allow", frozen=True)

    name: NonEmptyStr
    kind: NonEmptyStr = Field(description="Registered metric kind, e.g. `builtin.field`.")
    critical: StrictBool = False
    type: MetricType | None = Field(
        default=None,
        description="Overrides the default type of the `kind`, within what it accepts.",
    )
    direction: Direction | None = Field(
        default=None, description="Overrides the default direction of the `kind`."
    )


class StatsConfig(ContractModel):
    method: Literal["auto", "paired_bootstrap", "mcnemar"] = Field(
        default="auto", description="`auto` picks the test from the metric type."
    )
    resamples: PositiveInt = 10_000
    confidence: Annotated[float, Field(strict=True, gt=0, lt=1)] = 0.95
    min_effect: NonNegativeNumber = 0
    seed: StrictInt | None = None


GateCondition = Literal["regressed_critical", "regressed_any"]


def _default_fail_on() -> list[GateCondition]:
    return ["regressed_critical"]


class GateConfig(ContractModel):
    fail_on: list[GateCondition] = Field(default_factory=_default_fail_on)


class TraceResolverConfig(ContractModel):
    """Which trace resolver serves one source system, and with which parameters (RSC-03)."""

    kind: NonEmptyStr = Field(description="Registered resolver kind, e.g. `builtin.directory`.")
    params: JsonObject = Field(default_factory=dict, description="Parameters of the resolver.")


class SuiteConfig(ContractModel):
    """The parsed `magistrate.yaml`.

    Rule checked by the model only (JSON Schema cannot express it): metric names are unique.
    """

    SUPPORTED_SCHEMA_VERSIONS: ClassVar[tuple[int, ...] | None] = (1,)

    schema_version: Literal[1] = 1
    suite: CaseId
    target: TargetConfig
    dataset: DatasetConfig
    run: RunConfig = Field(default_factory=RunConfig)
    metrics: list[MetricConfig] = Field(min_length=1)
    stats: StatsConfig = Field(default_factory=StatsConfig)
    gate: GateConfig = Field(default_factory=GateConfig)
    trace_resolvers: dict[NonEmptyStr, TraceResolverConfig] = Field(
        default_factory=dict,
        description=(
            "Resolver per source system (the `system` of a `trace_ref`). Since contracts 0.10.0."
        ),
    )

    @model_validator(mode="after")
    def _metric_names_are_unique(self) -> Self:
        seen: set[str] = set()
        for metric in self.metrics:
            if metric.name in seen:
                msg = f"repeated metric name {metric.name!r}"
                raise ValueError(msg)
            seen.add(metric.name)
        return self
