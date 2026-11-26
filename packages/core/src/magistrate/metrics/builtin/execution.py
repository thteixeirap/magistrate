"""`builtin.field`, `builtin.cost`, `builtin.latency` and `builtin.no_error` (spec `metrics`).

What the target did not report is a `None` score, never zero: a missing measurement leaves the
case out of that metric's comparison.
"""

from pydantic import BaseModel, Field

from magistrate.metrics.base import BuildContext, MetricParams, Sample, Scorer, ScoreValue
from magistrate.metrics.builtin._common import BuiltinMetric, FunctionScorer

__all__ = ["COST", "FIELD", "LATENCY", "NO_ERROR"]


class FieldParams(MetricParams):
    field: str = Field(
        min_length=1, description="Name of the measurement in `outcome.measurements`."
    )


def _field(params: BaseModel | None, context: BuildContext) -> Scorer:
    assert isinstance(params, FieldParams)
    name = params.field
    return FunctionScorer(lambda sample: sample.outcome.measurements.get(name))


def _cost(sample: Sample) -> ScoreValue:
    return sample.outcome.usage.cost_usd


def _latency(sample: Sample) -> ScoreValue:
    return sample.latency_ms


def _no_error(sample: Sample) -> ScoreValue:
    return sample.outcome.error is None


FIELD = BuiltinMetric(
    frozenset({"continuous", "binary", "ordinal"}),
    "continuous",
    "higher_is_better",
    FieldParams,
    _field,
)
COST = BuiltinMetric(
    frozenset({"continuous"}),
    "continuous",
    "lower_is_better",
    None,
    lambda params, context: FunctionScorer(_cost),
)
LATENCY = BuiltinMetric(
    frozenset({"continuous"}),
    "continuous",
    "lower_is_better",
    None,
    lambda params, context: FunctionScorer(_latency),
)
NO_ERROR = BuiltinMetric(
    frozenset({"binary"}),
    "binary",
    "higher_is_better",
    None,
    lambda params, context: FunctionScorer(_no_error),
)
