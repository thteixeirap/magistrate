"""Case selection before the run: tag filter and deterministic sampling (DS-06, design D5).

The order key of a case is the SHA-256 of its `id`: no seed, so base and head of a pull request
pick the same cases, and adding a case to the dataset changes at most one case of a random
sample (min-hash).
"""

import hashlib
import json
from collections import defaultdict
from collections.abc import Collection, Sequence
from pathlib import Path

from pydantic import JsonValue

from magistrate.datasets.errors import Issue
from magistrate.datasets.hashing import canonical_json
from magistrate_contracts import Case, SampleConfig

__all__ = ["sample_issues", "select_cases"]

_MISSING = "<missing>"
"""Stratum key of the cases that lack the stratification field (never valid JSON)."""


def _order_key(case: Case) -> bytes:
    return hashlib.sha256(case.id.encode("utf-8")).digest()


def _stratum(case: Case, by: str) -> str:
    """Canonical key of the stratum of a case."""
    if by == "tags":
        return json.dumps(sorted(set(case.tags)), ensure_ascii=False)
    value: JsonValue = case.model_dump(mode="json")
    for segment in by.split("."):
        if not isinstance(value, dict) or segment not in value:
            return _MISSING
        value = value[segment]
    return canonical_json(value).decode("utf-8")


def _largest_remainder(total: int, weights: dict[str, int]) -> dict[str, int]:
    """Split `total` in proportion to `weights`; ties go to the smallest stratum key."""
    weight_sum = sum(weights.values())
    if weight_sum == 0:
        return dict.fromkeys(weights, 0)
    shares = {key: total * weight // weight_sum for key, weight in weights.items()}
    remainders = {key: total * weight % weight_sum for key, weight in weights.items()}
    extra = total - sum(shares.values())
    for key in sorted(weights, key=lambda key: (-remainders[key], key))[:extra]:
        shares[key] += 1
    return shares


def _stratified(cases: Sequence[Case], by: str, n: int) -> set[str]:
    strata: dict[str, list[Case]] = defaultdict(list)
    for case in cases:
        strata[_stratum(case, by)].append(case)
    floor = 1 if n >= len(strata) else 0
    sizes = {key: len(members) for key, members in strata.items()}
    remaining = n - floor * len(strata)
    extra = _largest_remainder(remaining, {key: size - floor for key, size in sizes.items()})
    chosen: set[str] = set()
    for key, members in strata.items():
        quota = floor + extra[key]
        chosen.update(case.id for case in sorted(members, key=_order_key)[:quota])
    return chosen


def select_cases(
    cases: Sequence[Case], *, tags: Collection[str] = (), sample: SampleConfig | None = None
) -> tuple[Case, ...]:
    """Filter by tag (any of them), then sample; the result keeps the order of `cases`."""
    wanted = set(tags)
    pool = [case for case in cases if not wanted or wanted.intersection(case.tags)]
    if sample is None or sample.n >= len(pool):
        return tuple(pool)
    if sample.strategy == "random":
        chosen = {case.id for case in sorted(pool, key=_order_key)[: sample.n]}
    else:
        chosen = _stratified(pool, sample.by or "tags", sample.n)
    return tuple(case for case in pool if case.id in chosen)


def sample_issues(sample: SampleConfig | None, config_path: Path) -> list[Issue]:
    """Problems of `dataset.sample` that the contract lets through (design D6)."""
    if sample is None:
        return []
    field = "dataset.sample.by"
    if sample.strategy == "random":
        if sample.by is not None:
            message = "`by` only applies to strategy 'stratified'"
            return [Issue(file=config_path, field=field, message=message)]
        return []
    if sample.by is None:
        message = "strategy 'stratified' needs `by` (e.g. `tags` or `metadata.difficulty`)"
        return [Issue(file=config_path, field=field, message=message)]
    if any(not segment or "[]" in segment for segment in sample.by.split(".")):
        message = f"invalid field path {sample.by!r}: use names separated by dots, without `[]`"
        return [Issue(file=config_path, field=field, message=message)]
    return []
