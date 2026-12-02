"""Judge calibration set: human labels for the outputs a `builtin.judge` rubric scores (JDG-06).

Written by people, so unknown fields are errors. Each item is self-contained (`input`, `output`
and `expected` are inline, not references to a run), so labels outlive the runs they came from.
Loading the file and running the judge over it is the core's job; this module only validates.
"""

from typing import ClassVar, Literal, Self

from pydantic import Field, JsonValue, model_validator

from magistrate_contracts._base import CaseId, ContractModel, JsonObject, NonEmptyStr, StrictInt

__all__ = ["CalibrationItem", "CalibrationSet"]


class CalibrationItem(ContractModel):
    """One output with the score a person gave it."""

    id: CaseId = Field(description="Identifier of the item, unique within the set.")
    input: JsonObject = Field(description="What the agent received.")
    output: JsonValue = Field(description="What the agent produced; any JSON value, `null` too.")
    expected: JsonValue = Field(default=None, description="Reference answer, if any.")
    label: StrictInt = Field(description="The human score, on the scale of the rubric.")
    note: NonEmptyStr | None = Field(
        default=None, description="Why the person gave this score, if worth saying."
    )


class CalibrationSet(ContractModel):
    """Human-labelled items to measure how much a judge agrees with people.

    Rule checked by the model only (JSON Schema cannot express it): the item `id`s are unique.
    """

    SUPPORTED_SCHEMA_VERSIONS: ClassVar[tuple[int, ...] | None] = (1,)

    schema_version: Literal[1] = 1
    rubric: NonEmptyStr | None = Field(
        default=None,
        description="Name of the rubric the labels refer to; informative only.",
    )
    items: list[CalibrationItem] = Field(
        min_length=1,
        description="The labelled items. Item `id`s must be unique (checked by the model only).",
    )

    @model_validator(mode="after")
    def _unique_ids(self) -> Self:
        seen: set[str] = set()
        repeated: set[str] = set()
        for item in self.items:
            (repeated if item.id in seen else seen).add(item.id)
        if repeated:
            msg = f"repeated item ids: {sorted(repeated)}"
            raise ValueError(msg)
        return self
