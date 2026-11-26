"""`builtin.exact_match`, `builtin.contains` and `builtin.regex` (spec `metrics`)."""

import re

from pydantic import BaseModel

from magistrate.metrics.base import BuildContext, MetricParamError, Sample, Scorer, ScoreValue
from magistrate.metrics.builtin._common import (
    BuiltinMetric,
    Factory,
    FunctionScorer,
    OutputParams,
    ReferenceParams,
    json_type,
)
from magistrate.metrics.paths import Missing
from magistrate.metrics.values import json_equal
from magistrate_contracts import MetricType

__all__ = ["CONTAINS", "EXACT_MATCH", "REGEX"]


class ExactMatchParams(ReferenceParams):
    ignore_case: bool = False


class ContainsParams(ReferenceParams):
    ignore_case: bool = False


class RegexParams(OutputParams):
    pattern: str
    full_match: bool = False
    ignore_case: bool = False


def _exact_match(params: BaseModel | None, context: BuildContext) -> Scorer:
    assert isinstance(params, ExactMatchParams)

    def score(sample: Sample) -> ScoreValue:
        reference = params.reference(sample.case)
        if isinstance(reference, Missing):
            return None  # the dataset says the metric does not apply to this case
        value = params.selected(sample)
        if isinstance(value, Missing):
            return 0.0  # the agent did not produce the field
        return json_equal(value, reference, ignore_case=params.ignore_case)

    return FunctionScorer(score)


def _contains(params: BaseModel | None, context: BuildContext) -> Scorer:
    assert isinstance(params, ContainsParams)
    if params.has_value and not isinstance(params.value, str):
        raise MetricParamError("value", f"must be a string, got {json_type(params.value)}")

    def score(sample: Sample) -> ScoreValue:
        reference = params.reference(sample.case)
        if isinstance(reference, Missing):
            return None
        if not isinstance(reference, str):
            msg = f"the reference from expected must be a string, got {json_type(reference)}"
            raise TypeError(msg)
        value = params.selected(sample)
        if not isinstance(value, str):
            return 0.0
        if params.ignore_case:
            return reference.casefold() in value.casefold()
        return reference in value

    return FunctionScorer(score)


def _regex(params: BaseModel | None, context: BuildContext) -> Scorer:
    assert isinstance(params, RegexParams)
    try:
        pattern = re.compile(params.pattern, re.IGNORECASE if params.ignore_case else 0)
    except re.error as exc:
        raise MetricParamError("pattern", f"invalid regular expression: {exc}") from None
    match = pattern.fullmatch if params.full_match else pattern.search

    def score(sample: Sample) -> ScoreValue:
        value = params.selected(sample)
        if not isinstance(value, str):
            return 0.0
        return match(value) is not None

    return FunctionScorer(score)


_BINARY: frozenset[MetricType] = frozenset({"binary"})


def _binary(params: type[BaseModel], factory: Factory) -> BuiltinMetric:
    return BuiltinMetric(_BINARY, "binary", "higher_is_better", params, factory)


EXACT_MATCH = _binary(ExactMatchParams, _exact_match)
CONTAINS = _binary(ContainsParams, _contains)
REGEX = _binary(RegexParams, _regex)
