"""Pieces shared by the built-in metrics: parameter models and the plugin record (design D10)."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Self

from pydantic import BaseModel, JsonValue, field_validator, model_validator

from magistrate.metrics.base import BuildContext, MetricParams, Sample, Scorer, ScoreValue
from magistrate.metrics.paths import MISSING, Missing, parse_path, select
from magistrate_contracts import Case, Direction, MetricType

__all__ = [
    "BuiltinMetric",
    "Factory",
    "FunctionScorer",
    "OutputParams",
    "ReferenceParams",
    "json_type",
]


@dataclass(frozen=True, slots=True)
class FunctionScorer:
    """A `Scorer` around a plain function."""

    function: Callable[[Sample], ScoreValue]

    def score(self, sample: Sample, /) -> ScoreValue:
        return self.function(sample)


Factory = Callable[[BaseModel | None, BuildContext], Scorer]


@dataclass(frozen=True, slots=True)
class BuiltinMetric:
    """A built-in `MetricPlugin`: its declaration plus the function that builds the scorer."""

    types: frozenset[MetricType]
    default_type: MetricType
    default_direction: Direction
    params: type[BaseModel] | None
    factory: Factory

    def build(self, params: BaseModel | None, context: BuildContext, /) -> Scorer:
        return self.factory(params, context)


def _check_path(value: str | None) -> str | None:
    if value is not None:
        parse_path(value)
    return value


class OutputParams(MetricParams):
    """`output_path`: what part of `outcome.output` is evaluated (default: all of it)."""

    output_path: str | None = None

    _output_path = field_validator("output_path")(_check_path)

    def selected(self, sample: Sample) -> JsonValue | Missing:
        path = parse_path(self.output_path) if self.output_path is not None else ()
        return select(sample.outcome.output, path)


class ReferenceParams(OutputParams):
    """The reference: a literal `value`, or `expected_path` inside the case `expected`.

    With neither, the reference is the whole `expected`. `value` may be any JSON value,
    `null` included, so whether it was given is read from `model_fields_set`.
    """

    value: JsonValue = None
    expected_path: str | None = None

    _expected_path = field_validator("expected_path")(_check_path)

    @model_validator(mode="after")
    def _one_reference(self) -> Self:
        if self.has_value and self.expected_path is not None:
            msg = "`value` and `expected_path` cannot be used together; choose one"
            raise ValueError(msg)
        return self

    @property
    def has_value(self) -> bool:
        return "value" in self.model_fields_set

    def reference(self, case: Case) -> JsonValue | Missing:
        """The reference value, or `MISSING` when the case does not provide it."""
        if self.has_value:
            return self.value
        if case.expected is None:
            return MISSING
        path = parse_path(self.expected_path) if self.expected_path is not None else ()
        return select(case.expected, path)


def json_type(value: JsonValue) -> str:
    """The JSON name of the type of `value`, for messages."""
    match value:
        case None:
            return "null"
        case bool():
            return "a boolean"
        case int() | float():
            return "a number"
        case str():
            return "a string"
        case list():
            return "an array"
        case _:
            return "an object"
