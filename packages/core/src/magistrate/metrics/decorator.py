"""`@metric`: a function of one pair becomes a metric plugin (design D11, PRD §9).

```python
@metric(type="binary")
def no_pii(sample: Sample) -> float:
    return 0.0 if CPF.search(json.dumps(sample.outcome.output)) else 1.0
```

Registered as an entry point of the `magistrate.metrics` group, `no_pii` is a `kind` without
parameters whose only type is the declared one. `name` and `critical` belong to the suite, not
to the function. The decorated object is still callable as the function, for unit tests.
"""

import functools
from collections.abc import Awaitable, Callable
from typing import get_args

from pydantic import BaseModel

from magistrate.metrics.base import BuildContext, Sample, Scorer, ScoreValue
from magistrate_contracts import Direction, MetricType

__all__ = ["FunctionMetric", "MetricFunction", "metric"]

MetricFunction = Callable[[Sample], ScoreValue | Awaitable[ScoreValue]]


class _FunctionScorer:
    __slots__ = ("_function",)

    def __init__(self, function: MetricFunction) -> None:
        self._function = function

    def score(self, sample: Sample, /) -> ScoreValue | Awaitable[ScoreValue]:
        return self._function(sample)


class FunctionMetric:
    """A `MetricPlugin` made from a function; calling it calls the function."""

    params: type[BaseModel] | None = None
    __name__: str
    __wrapped__: MetricFunction

    def __init__(
        self, function: MetricFunction, metric_type: MetricType, direction: Direction
    ) -> None:
        if metric_type not in get_args(MetricType):
            msg = f"unknown metric type {metric_type!r}; expected one of {get_args(MetricType)}"
            raise ValueError(msg)
        if direction not in get_args(Direction):
            msg = f"unknown direction {direction!r}; expected one of {get_args(Direction)}"
            raise ValueError(msg)
        self._function = function
        self.types: frozenset[MetricType] = frozenset({metric_type})
        self.default_type: MetricType = metric_type
        self.default_direction: Direction = direction
        functools.update_wrapper(self, function)

    def build(self, params: BaseModel | None, context: BuildContext, /) -> Scorer:
        return _FunctionScorer(self._function)

    def __call__(self, sample: Sample) -> ScoreValue | Awaitable[ScoreValue]:
        return self._function(sample)

    def __repr__(self) -> str:
        return f"<metric {getattr(self, '__qualname__', '?')} type={self.default_type}>"


def metric(
    *,
    type: MetricType,
    direction: Direction = "higher_is_better",
) -> Callable[[MetricFunction], FunctionMetric]:
    """Turn `function(sample) -> number | None` (or a coroutine function) into a metric."""

    def decorate(function: MetricFunction) -> FunctionMetric:
        return FunctionMetric(function, type, direction)

    return decorate
