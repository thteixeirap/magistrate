"""Calibration: how much the judge agrees with human labels (JDG-06, ADR-0016).

The measures are pure functions of two lists of integer scores on the scale of the rubric.
The target of section 11 of the PRD (Cohen's kappa >= 0.6) is the quadratic weighted kappa,
the usual choice for ordinal scales: 4 against 5 is a smaller disagreement than 1 against 5.
The unweighted kappa, the Spearman coefficient and the exact agreement are reported beside it.
A measure that is undefined (constant scores, no items) is `None`, never 0 or 1.

`run_calibration` asks the judge of a `builtin.judge` metric for the score of every labelled
item, through the same scorer a run uses: an item with the same `input`, `output` and
`expected` of a pair has the same request hash.
"""

import asyncio
import math
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import numpy as np
from pydantic import BaseModel, ConfigDict, ValidationError
from scipy.stats import spearmanr

from magistrate.datasets import Suite
from magistrate.datasets._json import StrictJsonError, loads_strict
from magistrate.datasets._yaml import YamlDocument, YamlError, compose
from magistrate.judge.metric import JudgeScorer
from magistrate.judge.prompt import PROMPT_VERSION
from magistrate.metrics.base import Sample, Scored
from magistrate_contracts import CalibrationItem, CalibrationSet, Case, CaseOutcome, RubricScale

__all__ = [
    "DEFAULT_MIN_KAPPA",
    "Agreement",
    "CalibrationError",
    "CalibrationItemResult",
    "CalibrationResult",
    "agreement",
    "load_calibration_set",
    "run_calibration",
]

DEFAULT_MIN_KAPPA: Final = 0.6
"""The target of PRD section 11."""

_SUFFIXES = {".json": "json", ".yaml": "yaml", ".yml": "yaml"}


class CalibrationError(ValueError):
    """The labels file or an item cannot be used; nothing was asked of the judge."""


# ------------------------------------------------------------------ the measures


@dataclass(frozen=True, slots=True)
class Agreement:
    weighted_kappa: float | None
    kappa: float | None
    spearman: float | None
    exact: float | None
    confusion: list[list[int]]
    """Rows are the human labels and columns the judge scores, both over the whole scale."""


def _confusion(labels: Sequence[int], scores: Sequence[int], scale: RubricScale) -> np.ndarray:
    size = scale.max - scale.min + 1
    matrix = np.zeros((size, size), dtype=np.int64)
    for label, score in zip(labels, scores, strict=True):
        matrix[label - scale.min, score - scale.min] += 1
    return matrix


def _weighted_kappa(matrix: np.ndarray) -> float | None:
    size = matrix.shape[0]
    total = matrix.sum()
    if total == 0 or size < 2:
        return None
    index = np.arange(size)
    weights = (index[:, None] - index[None, :]) ** 2 / (size - 1) ** 2
    observed = matrix / total
    expected = np.outer(matrix.sum(axis=1), matrix.sum(axis=0)) / total**2
    denominator = float((weights * expected).sum())
    if denominator == 0:
        return None
    return 1.0 - float((weights * observed).sum()) / denominator


def _kappa(matrix: np.ndarray) -> float | None:
    total = matrix.sum()
    if total == 0:
        return None
    observed = float(np.trace(matrix)) / float(total)
    expected = float((matrix.sum(axis=1) * matrix.sum(axis=0)).sum()) / float(total) ** 2
    if expected == 1:
        return None
    return float((observed - expected) / (1 - expected))


def _spearman(labels: Sequence[int], scores: Sequence[int]) -> float | None:
    if len(labels) < 2 or len(set(labels)) < 2 or len(set(scores)) < 2:
        return None
    value = float(spearmanr(labels, scores).statistic)
    return None if math.isnan(value) else value


def agreement(labels: Sequence[int], scores: Sequence[int], scale: RubricScale) -> Agreement:
    """The agreement of `scores` (the judge) with `labels` (people), item by item."""
    if len(labels) != len(scores):
        msg = f"{len(labels)} labels and {len(scores)} scores"
        raise ValueError(msg)
    matrix = _confusion(labels, scores, scale)
    total = int(matrix.sum())
    return Agreement(
        weighted_kappa=_weighted_kappa(matrix),
        kappa=_kappa(matrix),
        spearman=_spearman(labels, scores),
        exact=float(np.trace(matrix)) / total if total else None,
        confusion=matrix.tolist(),
    )


# ------------------------------------------------------------------ the labels file


def _item_name(data: object, index: int) -> str:
    items = data.get("items") if isinstance(data, dict) else None
    if isinstance(items, list) and index < len(items) and isinstance(items[index], dict):
        name = items[index].get("id")
        if isinstance(name, str) and name:
            return name
    return f"#{index + 1}"


def _parse(path: Path) -> object:
    syntax = _SUFFIXES.get(path.suffix.lower())
    if syntax is None:
        msg = f"{path}: must be a .yaml, .yml or .json file"
        raise CalibrationError(msg)
    try:
        text = path.read_text(encoding="utf-8").removeprefix("﻿")
    except (OSError, UnicodeDecodeError) as exc:
        msg = f"{path}: cannot read: {exc}"
        raise CalibrationError(msg) from None
    try:
        if syntax == "json":
            return loads_strict(text)
        document = compose(text)
        return YamlDocument.construct(document.root) if document.root is not None else None
    except (StrictJsonError, YamlError) as exc:
        msg = f"{path}: {exc}"
        raise CalibrationError(msg) from None


def load_calibration_set(path: Path, scorer: JudgeScorer) -> CalibrationSet:
    """Read and validate the labels file against the rubric of `scorer`.

    Raises `CalibrationError` naming the file and the item: a file that is not a
    `CalibrationSet`, a label outside the scale, an item without the `expected` the rubric needs.
    """
    data = _parse(path)
    try:
        labels = CalibrationSet.model_validate(data)
    except ValidationError as exc:
        found = []
        for error in exc.errors(include_url=False):
            loc = list(error["loc"])
            message = str(error["msg"]).removeprefix("Value error, ")
            if len(loc) >= 2 and loc[0] == "items" and isinstance(loc[1], int):
                where = ".".join(map(str, loc[2:]))
                prefix = f"item {_item_name(data, loc[1])}"
                found.append(f"{prefix}: {where}: {message}" if where else f"{prefix}: {message}")
            else:
                where = ".".join(map(str, loc))
                found.append(f"{where}: {message}" if where else message)
        raise CalibrationError(f"{path}: " + "; ".join(found)) from None
    rubric = scorer.rubric.rubric
    scale = rubric.scale
    for item in labels.items:
        if not scale.min <= item.label <= scale.max:
            msg = (
                f"{path}: item {item.id}: label {item.label} is outside "
                f"the rubric scale {scale.min}..{scale.max}"
            )
            raise CalibrationError(msg)
        if rubric.include_expected and item.expected is None:
            msg = f"{path}: item {item.id}: the rubric uses `expected` and the item has none"
            raise CalibrationError(msg)
    return labels


# ------------------------------------------------------------------ the result


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class CalibrationItemResult(_Model):
    id: str
    label: int
    score: int | None = None
    rationale: str | None = None
    request_hash: str | None = None
    source: str | None = None
    error: str | None = None


class CalibrationResult(_Model):
    metric: str
    provider: str
    model: str
    mode: str
    rubric_hash: str
    prompt_version: int
    scale_min: int
    scale_max: int
    items: int
    scored: int
    weighted_kappa: float | None
    kappa: float | None
    spearman: float | None
    exact_agreement: float | None
    confusion: list[list[int]]
    threshold: float
    passed: bool
    results: list[CalibrationItemResult]


def _error(exc: Exception, limit: int = 200) -> str:
    detail = str(exc)
    message = f"{type(exc).__name__}: {detail}" if detail else type(exc).__name__
    return message if len(message) <= limit else message[: limit - 1] + "…"


async def _score_item(scorer: JudgeScorer, item: CalibrationItem) -> CalibrationItemResult:
    sample = Sample(
        case=Case(id=item.id, input=item.input, expected=item.expected),
        outcome=CaseOutcome(output=item.output),
        latency_ms=0.0,
        repetition=0,
    )
    try:
        scored = await scorer.score(sample)
    except Exception as exc:
        return CalibrationItemResult(id=item.id, label=item.label, error=_error(exc))
    if not isinstance(scored, Scored) or scored.value is None:
        return CalibrationItemResult(id=item.id, label=item.label, error="no score")
    return CalibrationItemResult(
        id=item.id,
        label=item.label,
        score=int(scored.value),
        rationale=scored.rationale,
        request_hash=scored.judge.request_hash if scored.judge else None,
        source=scored.judge.source if scored.judge else None,
    )


async def run_calibration(
    labels: CalibrationSet,
    suite: Suite,
    scorer: JudgeScorer,
    *,
    metric: str,
    min_kappa: float = DEFAULT_MIN_KAPPA,
) -> CalibrationResult:
    """Ask the judge for the score of every item and measure the agreement with the labels."""
    semaphore = asyncio.Semaphore(max(1, suite.config.run.concurrency))

    async def one(item: CalibrationItem) -> CalibrationItemResult:
        async with semaphore:
            return await _score_item(scorer, item)

    results = list(await asyncio.gather(*(one(item) for item in labels.items)))
    scale = scorer.rubric.rubric.scale
    scored = [result for result in results if result.score is not None]
    measures = agreement(
        [result.label for result in scored],
        [result.score for result in scored if result.score is not None],
        scale,
    )
    definition = scorer.judge_definition
    passed = (
        measures.weighted_kappa is not None
        and measures.weighted_kappa >= min_kappa
        and len(scored) == len(results)
    )
    return CalibrationResult(
        metric=metric,
        provider=definition.provider,
        model=definition.model,
        mode=definition.mode,
        rubric_hash=definition.rubric_hash,
        prompt_version=PROMPT_VERSION,
        scale_min=scale.min,
        scale_max=scale.max,
        items=len(results),
        scored=len(scored),
        weighted_kappa=measures.weighted_kappa,
        kappa=measures.kappa,
        spearman=measures.spearman,
        exact_agreement=measures.exact,
        confusion=measures.confusion,
        threshold=min_kappa,
        passed=passed,
        results=results,
    )
