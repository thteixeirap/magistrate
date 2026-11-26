"""`builtin.similarity`: ROUGE-L F1 between two texts, without dependencies (design D8).

Tokens are the runs of letters and digits after NFKC normalization and case folding. The LCS
uses two rows of dynamic programming: O(n·m) time, O(min(n, m)) memory.
"""

import re
import unicodedata
from typing import Literal

from pydantic import BaseModel

from magistrate.metrics.base import BuildContext, MetricParamError, Sample, Scorer, ScoreValue
from magistrate.metrics.builtin._common import (
    BuiltinMetric,
    FunctionScorer,
    ReferenceParams,
    json_type,
)
from magistrate.metrics.paths import Missing

__all__ = ["SIMILARITY", "rouge_l", "tokens"]

_TOKEN = re.compile(r"\w+")


def tokens(text: str) -> list[str]:
    return _TOKEN.findall(unicodedata.normalize("NFKC", text).casefold())


def _lcs(a: list[str], b: list[str]) -> int:
    if len(a) < len(b):
        a, b = b, a
    previous = [0] * (len(b) + 1)
    for token in a:
        current = [0]
        for j, other in enumerate(b, start=1):
            current.append(previous[j - 1] + 1 if token == other else max(previous[j], current[-1]))
        previous = current
    return previous[-1]


def rouge_l(candidate: str, reference: str) -> float:
    """F1 of ROUGE-L: 1 when both have no tokens, 0 when only one has none."""
    cand, ref = tokens(candidate), tokens(reference)
    if not cand and not ref:
        return 1.0
    if not cand or not ref:
        return 0.0
    lcs = _lcs(cand, ref)
    if lcs == 0:
        return 0.0
    precision, recall = lcs / len(cand), lcs / len(ref)
    return 2 * precision * recall / (precision + recall)


class SimilarityParams(ReferenceParams):
    method: Literal["rouge_l"] = "rouge_l"


def _similarity(params: BaseModel | None, context: BuildContext) -> Scorer:
    assert isinstance(params, SimilarityParams)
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
        return rouge_l(value, reference)

    return FunctionScorer(score)


SIMILARITY = BuiltinMetric(
    frozenset({"continuous"}), "continuous", "higher_is_better", SimilarityParams, _similarity
)
