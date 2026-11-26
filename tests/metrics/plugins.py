"""Metric plugins loaded by the registry tests through hand-built entry points."""

import asyncio
import json
import re

from pydantic import BaseModel

from magistrate.metrics import BuildContext, MetricParams, Sample, Scorer, ScoreValue, metric

CPF = re.compile(r"\d{3}\.\d{3}\.\d{3}-\d{2}")


@metric(type="binary")
def no_pii(sample: Sample) -> float:
    text = json.dumps(sample.outcome.output, ensure_ascii=False)
    return 0.0 if CPF.search(text) else 1.0


@metric(type="continuous", direction="lower_is_better")
async def slow_length(sample: Sample) -> float:
    await asyncio.sleep(0)
    return float(len(str(sample.outcome.output)))


@metric(type="continuous")
def picky(sample: Sample) -> float:
    output = sample.outcome.output
    assert isinstance(output, dict)
    return float(len(str(output["text"])))  # KeyError when the output has no `text`


class _ThresholdParams(MetricParams):
    threshold: float


class _ThresholdScorer:
    def __init__(self, threshold: float) -> None:
        self.threshold = threshold

    def score(self, sample: Sample, /) -> ScoreValue:
        value = sample.outcome.measurements.get("value")
        return None if value is None else value >= self.threshold


class Threshold:
    types = frozenset({"binary"})
    default_type = "binary"
    default_direction = "higher_is_better"
    params: type[BaseModel] = _ThresholdParams

    def build(self, params: BaseModel | None, context: BuildContext, /) -> Scorer:
        assert isinstance(params, _ThresholdParams)
        return _ThresholdScorer(params.threshold)


threshold = Threshold()


class _LenientParams(BaseModel):  # extra="ignore", Pydantic's default
    threshold: float


class _Lenient(Threshold):
    params = _LenientParams

    def build(self, params: BaseModel | None, context: BuildContext, /) -> Scorer:
        assert isinstance(params, _LenientParams)
        return _ThresholdScorer(params.threshold)


lenient = _Lenient()

not_a_plugin = object()


class _BadTypes(Threshold):
    types = frozenset({"percent"})


bad_types = _BadTypes()


class _Exploding(Threshold):
    def build(self, params: BaseModel | None, context: BuildContext, /) -> Scorer:
        raise RuntimeError("boom")


exploding = _Exploding()
