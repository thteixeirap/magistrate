"""Judge rubric: the YAML file a `builtin.judge` metric points to (JDG-01, ADR-0006).

Written by people, so unknown fields are errors (design D3 of contracts-v1). Loading the YAML
and resolving its path is the core's job; this module only validates data.
"""

from typing import ClassVar, Literal, Self

from pydantic import Field, model_validator

from magistrate_contracts._base import ContractModel, NonEmptyStr, StrictBool, StrictInt

__all__ = ["Rubric", "RubricAnchor", "RubricScale"]


class RubricScale(ContractModel):
    """Integer scale of the score. Rule checked by the model only: `min < max`."""

    min: StrictInt
    max: StrictInt

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.min >= self.max:
            msg = f"scale min ({self.min}) must be less than max ({self.max})"
            raise ValueError(msg)
        return self


class RubricAnchor(ContractModel):
    """What one level of the scale means."""

    score: StrictInt
    description: NonEmptyStr


class Rubric(ContractModel):
    """What the judge evaluates and how it scores.

    Rules checked by the model only (JSON Schema cannot express them): `scale.min < scale.max`;
    every anchor `score` is within the scale and appears once.
    """

    SUPPORTED_SCHEMA_VERSIONS: ClassVar[tuple[int, ...] | None] = (1,)

    schema_version: Literal[1] = 1
    name: NonEmptyStr | None = None
    description: NonEmptyStr | None = None
    criteria: NonEmptyStr = Field(description="What the judge evaluates, in plain text.")
    scale: RubricScale
    anchors: list[RubricAnchor] = Field(
        default_factory=list, description="What some or all levels of the scale mean."
    )
    include_input: StrictBool = Field(
        default=True, description="Whether the judge sees the case `input`."
    )
    include_expected: StrictBool = Field(
        default=False,
        description=(
            "Whether the judge sees the case `expected`; a case without one is not scored."
        ),
    )

    include_trajectory: StrictBool = Field(
        default=False,
        description=(
            "Whether the judge sees the trajectory of the execution (the steps behind the "
            "`trace_ref` of each outcome). Since contracts 0.10.0."
        ),
    )

    @model_validator(mode="after")
    def _anchors_within_scale(self) -> Self:
        scores = [anchor.score for anchor in self.anchors]
        outside = sorted(s for s in scores if not self.scale.min <= s <= self.scale.max)
        if outside:
            msg = f"anchors {outside} are outside the scale {self.scale.min}..{self.scale.max}"
            raise ValueError(msg)
        repeated = sorted({s for s in scores if scores.count(s) > 1})
        if repeated:
            msg = f"anchors {repeated} appear more than once"
            raise ValueError(msg)
        return self
