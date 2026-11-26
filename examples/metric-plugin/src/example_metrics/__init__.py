"""Example metric plugin for Magistrate, installed apart from the core.

- `example.no_pii`: a function decorated with `@metric`; 0 when the output contains a CPF or
  an e-mail address, 1 otherwise.
- `example.keyword_coverage`: a plugin with parameters; the fraction of `keywords` found in
  the selected part of the output.

Both are registered in `pyproject.toml` under `[project.entry-points."magistrate.metrics"]`.
"""

import json
import re

from pydantic import BaseModel, Field, JsonValue, field_validator

from magistrate import Sample, metric
from magistrate.metrics import (
    BuildContext,
    MetricParams,
    MetricType,
    Missing,
    Scorer,
    ScoreValue,
    parse_path,
    select,
)
from magistrate_contracts import Direction

__all__ = ["KeywordCoverage", "KeywordCoverageParams", "keyword_coverage", "no_pii"]

CPF = re.compile(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")


def _text(value: JsonValue | Missing) -> str:
    if isinstance(value, Missing):
        return ""
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


@metric(type="binary")
def no_pii(sample: Sample) -> float:
    """1 when the output has no CPF and no e-mail address."""
    text = _text(sample.outcome.output)
    return 0.0 if CPF.search(text) or EMAIL.search(text) else 1.0


class KeywordCoverageParams(MetricParams):
    keywords: list[str] = Field(min_length=1)
    output_path: str | None = None

    @field_validator("output_path")
    @classmethod
    def _valid_path(cls, value: str | None) -> str | None:
        if value is not None:
            parse_path(value)
        return value


class _KeywordCoverageScorer:
    def __init__(self, keywords: list[str], path: tuple[str, ...]) -> None:
        self._keywords = [keyword.casefold() for keyword in keywords]
        self._path = path

    def score(self, sample: Sample, /) -> ScoreValue:
        text = _text(select(sample.outcome.output, self._path)).casefold()
        found = sum(1 for keyword in self._keywords if keyword in text)
        return found / len(self._keywords)


class KeywordCoverage:
    """A plugin with parameters: the `MetricPlugin` protocol, without inheriting from the core."""

    types: frozenset[MetricType] = frozenset({"continuous"})
    default_type: MetricType = "continuous"
    default_direction: Direction = "higher_is_better"
    params: type[BaseModel] | None = KeywordCoverageParams

    def build(self, params: BaseModel | None, context: BuildContext, /) -> Scorer:
        assert isinstance(params, KeywordCoverageParams)
        path = parse_path(params.output_path) if params.output_path is not None else ()
        return _KeywordCoverageScorer(params.keywords, path)


keyword_coverage = KeywordCoverage()
