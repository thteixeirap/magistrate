"""A/B of N variants over recorded runs, with Holm-Bonferroni per metric (UC-4, STA-07).

Each variant is a recorded run of the same suite. For every metric the comparable pairs of
variants form one family: each pair gets the paired comparison of `magistrate.stats`, a raw
p-value and a Holm-adjusted one. The interval, MDE and verdict shown are those of the pair's
Holm step, `1 - alpha / (m - k + 1)` (ADR-0017), so they never contradict the adjusted p-value.
With two variants the result is the one of `compare_runs`.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np

from magistrate.compare import PairedValues, paired_values
from magistrate.metrics.aggregate import case_means
from magistrate.stats.compare import MethodError, MetricComparison, Verdict, compare_paired, seed_of
from magistrate.stats.multiple import holm_adjust, holm_levels
from magistrate.stats.randomization import sign_flip_p_value
from magistrate_contracts import Direction, MetricType, RunArtifact, StatsConfig

__all__ = [
    "MetricVariants",
    "PairResult",
    "Variant",
    "VariantComparison",
    "VariantError",
    "compare_variants",
]

_LEVEL_TOLERANCE = 1e-12
_MIN_PAIRS = 2


class VariantError(ValueError):
    """The variants cannot be compared (too few, different suites, repeated run or label)."""


@dataclass(frozen=True, slots=True)
class Variant:
    label: str
    run: RunArtifact


@dataclass(frozen=True, slots=True)
class PairResult:
    """Variant `head` against variant `base` on one metric (the effect is `head - base`)."""

    base: str
    head: str
    comparison: MetricComparison | None
    """At the Holm step level; the plain comparison for a pair outside the family."""
    level: float | None
    p_value: float | None
    p_holm: float | None
    verdict: Verdict | None
    problem: str | None = None
    base_only: int = 0
    head_only: int = 0
    notes: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class MetricVariants:
    name: str
    type: MetricType | None
    direction: Direction | None
    critical: bool
    means: dict[str, float | None]
    """Mean over the cases of each variant, by label; `None` when the variant lacks the metric."""
    pairs: list[PairResult] = field(default_factory=list)
    family_size: int = 0


@dataclass(frozen=True, slots=True)
class VariantComparison:
    suite: str
    variants: list[Variant]
    dataset_changed: bool
    stats: StatsConfig
    decision_metric: str
    metrics: list[MetricVariants]
    winner: str | None
    best: str | None
    """The variant of best mean on the decision metric."""
    not_behind: tuple[str, ...] = ()
    """Variants not significantly behind `best` (it included); the technical tie when no winner."""


def _validate(variants: Sequence[Variant]) -> None:
    if len(variants) < 2:
        msg = "an A/B needs at least two variants"
        raise VariantError(msg)
    suites = sorted({variant.run.suite for variant in variants})
    if len(suites) > 1:
        msg = "the runs belong to different suites: " + ", ".join(repr(s) for s in suites)
        raise VariantError(msg)
    seen_runs: set[str] = set()
    seen_labels: set[str] = set()
    for variant in variants:
        if variant.run.run_id in seen_runs:
            msg = f"run {variant.run.run_id} appears more than once"
            raise VariantError(msg)
        if variant.label in seen_labels:
            msg = f"the label {variant.label!r} appears more than once"
            raise VariantError(msg)
        seen_runs.add(variant.run.run_id)
        seen_labels.add(variant.label)


def _names(variants: Sequence[Variant]) -> list[str]:
    names: list[str] = []
    for variant in variants:
        run = variant.run
        names.extend(n for n in (list(run.metrics) or list(run.aggregates)) if n not in names)
    return names


def _decision_metric(variants: Sequence[Variant], requested: str | None, names: list[str]) -> str:
    if requested is not None:
        if requested not in names:
            msg = f"the decision metric {requested!r} is not in any variant"
            raise VariantError(msg)
        return requested
    first = variants[0].run
    for name, definition in first.metrics.items():
        if definition.critical:
            return name
    own = list(first.metrics) or list(first.aggregates)
    if not own:
        msg = f"variant {variants[0].label!r} has no metrics"
        raise VariantError(msg)
    return own[0]


def _mean(run: RunArtifact, name: str) -> float | None:
    values = list(case_means(run.cases, name).values())
    return float(np.mean(values)) if values else None


def _raw_pair(
    values: PairedValues, base: str, head: str, stats: StatsConfig
) -> tuple[PairResult, MetricComparison | None]:
    """The plain comparison of a pair; its `comparison` is `None` when the pair has none."""
    problem = values.problem
    comparison = None
    if problem is None:
        assert values.type is not None
        assert values.direction is not None
        try:
            comparison = compare_paired(
                values.base,
                values.head,
                metric_type=values.type,
                direction=values.direction,
                config=stats,
            )
        except MethodError as exc:
            problem = str(exc)
    p_value = None
    if comparison is not None:
        p_value = comparison.p_value  # the exact McNemar test
        if comparison.method == "paired_bootstrap" and comparison.n >= _MIN_PAIRS:
            # The bootstrap has no p-value of its own: a sign-flip randomization test of the
            # paired differences gives the valid one Holm needs (ADR-0017).
            p_value = sign_flip_p_value(
                np.asarray(values.head) - np.asarray(values.base),
                resamples=stats.resamples,
                rng=np.random.default_rng(seed_of(stats)),
            )
    return (
        PairResult(
            base=base,
            head=head,
            comparison=comparison,
            level=None if comparison is None else comparison.confidence,
            p_value=p_value,
            p_holm=None,
            verdict=None if comparison is None else comparison.verdict,
            problem=problem,
            base_only=values.base_only,
            head_only=values.head_only,
            notes=values.notes,
        ),
        comparison,
    )


def _compare_metric(name: str, variants: Sequence[Variant], stats: StatsConfig) -> MetricVariants:
    raw: list[tuple[PairResult, PairedValues]] = []
    for j in range(1, len(variants)):
        for i in range(j):
            values = paired_values(name, variants[i].run, variants[j].run, stats)
            pair, _ = _raw_pair(values, variants[i].label, variants[j].label, stats)
            raw.append((pair, values))
    # A pair with fewer than two cases has no p-value: like a missing metric, it is left out.
    family = [index for index, (pair, _) in enumerate(raw) if pair.p_value is not None]
    p_values = [raw[index][0].p_value or 0.0 for index in family]
    adjusted = holm_adjust(p_values)
    levels = holm_levels(p_values, stats.confidence)
    alpha = 1 - stats.confidence
    pairs = [pair for pair, _ in raw]
    for index, p_holm, level in zip(family, adjusted, levels, strict=True):
        pair, values = raw[index]
        comparison = pair.comparison
        assert comparison is not None
        assert values.type is not None
        assert values.direction is not None
        if abs(level - stats.confidence) > _LEVEL_TOLERANCE:
            comparison = compare_paired(
                values.base,
                values.head,
                metric_type=values.type,
                direction=values.direction,
                config=stats.model_copy(update={"confidence": level}),
            )
        verdict: Verdict = comparison.verdict if p_holm < alpha else "inconclusive"
        pairs[index] = PairResult(
            base=pair.base,
            head=pair.head,
            comparison=comparison,
            level=level,
            p_value=pair.p_value,
            p_holm=p_holm,
            verdict=verdict,
            base_only=pair.base_only,
            head_only=pair.head_only,
            notes=pair.notes,
        )
    reference = next((values for _, values in raw if values.type is not None), None)
    return MetricVariants(
        name=name,
        type=None if reference is None else reference.type,
        direction=None if reference is None else reference.direction,
        critical=any(values.critical for _, values in raw),
        means={
            variant.label: _mean(variant.run, name) if name in _own(variant.run) else None
            for variant in variants
        },
        pairs=pairs,
        family_size=len(family),
    )


def _own(run: RunArtifact) -> list[str]:
    return list(run.metrics) or list(run.aggregates)


def _beats(pair: PairResult, label: str) -> bool:
    """Whether `label` is better than the other variant of `pair`, with corrected verdict."""
    if pair.verdict == "improved":
        return pair.head == label
    if pair.verdict == "regressed":
        return pair.base == label
    return False


def _elect(
    variants: Sequence[Variant], metric: MetricVariants
) -> tuple[str | None, str | None, tuple[str, ...]]:
    """Winner, best-mean variant and the variants not significantly behind it."""
    labels = [variant.label for variant in variants]
    means = {label: mean for label, mean in metric.means.items() if mean is not None}
    if not means:
        return None, None, ()
    pick = max if metric.direction != "lower_is_better" else min
    best = pick(labels, key=lambda label: _rank(means, label, metric.direction))
    winner = None
    for label in labels:
        rivals = [pair for pair in metric.pairs if label in (pair.base, pair.head)]
        if len(rivals) == len(labels) - 1 and all(_beats(pair, label) for pair in rivals):
            winner = label
            break
    # Only variants measured against the best can tie with it: a pair without a comparison
    # (metric missing, method not applicable) says nothing.
    tied = {best} | {
        pair.base if pair.head == best else pair.head
        for pair in metric.pairs
        if best in (pair.base, pair.head) and pair.comparison is not None and not _beats(pair, best)
    }
    return winner, best, tuple(label for label in labels if label in tied and label in means)


def _rank(means: dict[str, float], label: str, direction: Direction | None) -> float:
    """Sort key that makes the first label of best mean win ties; `-inf` for no mean."""
    mean = means.get(label)
    if mean is None:
        return -np.inf if direction != "lower_is_better" else np.inf
    return mean


def compare_variants(
    variants: Sequence[Variant], stats: StatsConfig, decision_metric: str | None = None
) -> VariantComparison:
    """Compare every pair of `variants` on every metric, Holm-corrected per metric (STA-07)."""
    _validate(variants)
    names = _names(variants)
    decision = _decision_metric(variants, decision_metric, names)
    metrics = [_compare_metric(name, variants, stats) for name in names]
    chosen = next(metric for metric in metrics if metric.name == decision)
    winner, best, not_behind = _elect(variants, chosen)
    return VariantComparison(
        suite=variants[0].run.suite,
        variants=list(variants),
        dataset_changed=len({variant.run.dataset_hash for variant in variants}) > 1,
        stats=stats,
        decision_metric=decision,
        metrics=metrics,
        winner=winner,
        best=best,
        not_behind=not_behind,
    )
