"""Metrics: the scorer port, the registry of kinds and the scoring of a run (spec `metrics`).

Plugin authors use `metric` (a function of one pair) or implement `MetricPlugin` with a
`MetricParams` model when the metric takes parameters. See `docs/metrics.md`.
"""

from magistrate.metrics.base import (
    BuildContext,
    MetricParamError,
    MetricParams,
    MetricPlugin,
    Sample,
    Scored,
    Scorer,
    ScoreValue,
)
from magistrate.metrics.decorator import FunctionMetric, metric
from magistrate.metrics.paths import MISSING, Missing, parse_path, select
from magistrate_contracts import Direction, MetricType

__all__ = [
    "MISSING",
    "BuildContext",
    "Direction",
    "FunctionMetric",
    "MetricParamError",
    "MetricParams",
    "MetricPlugin",
    "MetricType",
    "Missing",
    "Sample",
    "ScoreValue",
    "Scored",
    "Scorer",
    "metric",
    "parse_path",
    "select",
]
