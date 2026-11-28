"""Building blocks shared by every contract: base models, version check and annotated types.

Every constraint that JSON Schema can express is declared with `Field(...)`, so the exported
schemas accept and reject the same documents as the models (design D4). The few rules that
JSON Schema cannot express live in `model_validator`s next to the models that need them.
"""

from datetime import datetime, timedelta
from typing import Annotated, ClassVar, Literal

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    model_validator,
)

__all__ = [
    "CaseId",
    "ContractModel",
    "Direction",
    "FieldPath",
    "FieldPaths",
    "FiniteNumber",
    "HttpUrlStr",
    "JsonObject",
    "MetricType",
    "NonEmptyStr",
    "NonNegativeInt",
    "NonNegativeNumber",
    "PositiveInt",
    "PositiveNumber",
    "Sha256",
    "StrictBool",
    "StrictInt",
    "Tags",
    "Traceparent",
    "Ulid",
    "UtcDatetime",
    "WireModel",
    "require_unique",
]


class _Contract(BaseModel):
    """Checks `schema_version` before any other field, with a message that names the contract.

    Top-level contracts set `SUPPORTED_SCHEMA_VERSIONS`; nested types leave it as `None`. This
    is the hook where an upcaster from an older major version will go (CT-03).
    """

    SUPPORTED_SCHEMA_VERSIONS: ClassVar[tuple[int, ...] | None] = None

    @model_validator(mode="before")
    @classmethod
    def _check_schema_version(cls, data: object) -> object:
        supported = cls.SUPPORTED_SCHEMA_VERSIONS
        if supported is None or not isinstance(data, dict) or "schema_version" not in data:
            return data
        received = data["schema_version"]
        # `type(...) is int` keeps `true` and `1.0` out: `Literal[1]` alone would accept both.
        if type(received) is not int or received not in supported:
            msg = (
                f"{cls.__name__}: unsupported schema_version {received!r}; "
                f"supported versions: {list(supported)}"
            )
            raise ValueError(msg)
        return data


class ContractModel(_Contract):
    """Documents written by people (dataset cases, suite config): unknown fields are errors."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class WireModel(_Contract):
    """Documents written by machines and read by other versions: unknown fields are dropped."""

    model_config = ConfigDict(extra="ignore", frozen=True)


NonEmptyStr = Annotated[str, Field(min_length=1)]

MetricType = Literal["binary", "continuous", "ordinal"]
"""What a metric's scores are: 0/1, any finite number, or integers (MET-04)."""

Direction = Literal["higher_is_better", "lower_is_better"]
"""Which way a metric improves (MET-04)."""

CaseId = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")]
"""Stable case identifier: letters, digits and `._:-`, starting with a letter or digit."""

Ulid = Annotated[str, Field(pattern=r"^[0-7][0-9A-HJKMNP-TV-Z]{25}$")]
"""ULID in canonical Crockford base32 (uppercase). The contracts validate; the core generates."""

Sha256 = Annotated[str, Field(pattern=r"^sha256:[0-9a-f]{64}$")]

Traceparent = Annotated[str, Field(pattern=r"^[0-9a-f]{2}-[0-9a-f]{32}-[0-9a-f]{16}-[0-9a-f]{2}$")]
"""W3C Trace Context `traceparent` header value."""

HttpUrlStr = Annotated[str, Field(pattern=r"^https?://\S+$")]
"""An http(s) URL kept verbatim: `HttpUrl` would normalize it and break round trips."""

FiniteNumber = Annotated[float, Field(strict=True, allow_inf_nan=False)]
"""A finite JSON number. Strict, so booleans are rejected; integers are still accepted."""

NonNegativeNumber = Annotated[float, Field(strict=True, allow_inf_nan=False, ge=0)]

PositiveNumber = Annotated[float, Field(strict=True, allow_inf_nan=False, gt=0)]

NonNegativeInt = Annotated[int, Field(strict=True, ge=0)]

PositiveInt = Annotated[int, Field(strict=True, gt=0)]

StrictInt = Annotated[int, Field(strict=True)]

StrictBool = Annotated[bool, Field(strict=True)]

JsonObject = dict[str, JsonValue]


def _require_utc(value: datetime) -> datetime:
    if value.utcoffset() != timedelta(0):
        msg = "timestamp must be in UTC (offset Z or +00:00)"
        raise ValueError(msg)
    return value


UtcDatetime = Annotated[
    AwareDatetime,
    AfterValidator(_require_utc),
    Field(json_schema_extra={"pattern": r"(?:[Zz]|[+-]00:00)$"}),
]
"""Timezone-aware timestamp with a zero offset; serialized with a trailing `Z`."""


def require_unique[T: str](values: list[T]) -> list[T]:
    """`values` unchanged, or `ValueError` naming the repeated ones."""
    seen: set[str] = set()
    repeated: set[str] = set()
    for value in values:
        (repeated if value in seen else seen).add(value)
    if repeated:
        msg = f"repeated values: {sorted(repeated)}"
        raise ValueError(msg)
    return values


Tags = Annotated[
    list[NonEmptyStr],
    AfterValidator(require_unique),
    Field(json_schema_extra={"uniqueItems": True}),
]


FieldPath = Annotated[
    str,
    Field(
        pattern=r"^(?:input|expected|metadata)(?:\[\])?(?:\.[^.\[\]]+(?:\[\])?)*$",
        description=(
            "Dotted path to a case field, from `input`, `expected` or `metadata`; "
            "a segment ending in `[]` walks every item of a list, e.g. `input.attachments[]`."
        ),
    ),
]
"""Path to a field inside a dataset case (used by `dataset.refs`)."""

FieldPaths = Annotated[
    list[FieldPath],
    AfterValidator(require_unique),
    Field(json_schema_extra={"uniqueItems": True}),
]
