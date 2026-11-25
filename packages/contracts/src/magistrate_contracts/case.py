"""Dataset case (DS-02): the unit the runner sends to a target."""

from typing import ClassVar, Literal

from pydantic import ConfigDict, Field, JsonValue

from magistrate_contracts._base import CaseId, ContractModel, JsonObject, Tags

__all__ = ["Case", "RequestCase"]


class Case(ContractModel):
    """One dataset entry, as written by a person: unknown fields are rejected."""

    SUPPORTED_SCHEMA_VERSIONS: ClassVar[tuple[int, ...] | None] = (1,)

    schema_version: Literal[1] = 1
    id: CaseId = Field(description="Stable identifier, unique within the dataset.")
    input: JsonObject = Field(description="What the target receives.")
    expected: JsonValue = Field(default=None, description="Reference answer for scorers, if any.")
    tags: Tags = Field(default_factory=list)
    metadata: JsonObject = Field(default_factory=dict)


class RequestCase(Case):
    """The case embedded in a `CaseRequest`: written by the runner, so unknown fields are dropped.

    Without this, a case serialized by a newer runner (with a new optional field) would make
    every request fail on a target pinned to an older contracts version (design D3).
    """

    model_config = ConfigDict(extra="ignore", frozen=True)
