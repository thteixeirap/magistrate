"""Comparing two runs metric by metric (UC-2, STA-02 to STA-05).

Reads the `RunArtifact`s, pairs the cases and hands the per-case values to the pure
`magistrate.stats`. A metric that cannot be compared (missing in one run, type or direction
changed, method not applicable) is reported with the reason instead of a verdict.
"""

from dataclasses import dataclass, field, replace

from magistrate.metrics.aggregate import case_means
from magistrate.stats.compare import MethodError, MetricComparison, compare_paired
from magistrate_contracts import (
    Direction,
    ExecutionMode,
    MetricType,
    RunArtifact,
    StatsConfig,
)

__all__ = [
    "MetricResult",
    "PairedValues",
    "RunComparison",
    "RunMismatchError",
    "compare_runs",
    "comparison_notes",
    "hybrid_note",
    "mode_warning",
    "other_baseline_note",
    "paired_values",
]


class RunMismatchError(ValueError):
    """The two runs cannot be compared at all (different suites)."""


@dataclass(frozen=True, slots=True)
class MetricResult:
    name: str
    type: MetricType | None
    direction: Direction | None
    critical: bool
    comparison: MetricComparison | None
    problem: str | None = None
    base_only: int = 0
    """Cases scored only in the base run, left out of the pairing."""
    head_only: int = 0
    notes: tuple[str, ...] = ()
    base_critical: bool = False
    """Critical in the base run: the gate fails when such a metric cannot be compared."""


@dataclass(frozen=True, slots=True)
class RunComparison:
    suite: str
    base_run_id: str
    head_run_id: str
    dataset_changed: bool
    stats: StatsConfig
    metrics: list[MetricResult] = field(default_factory=list)
    base_mode: ExecutionMode = ExecutionMode.LIVE
    head_mode: ExecutionMode = ExecutionMode.LIVE
    hybrid: bool = False
    """The head ran in `hybrid` against this very base (RUN-11, ADR-0011 D5)."""
    head_baseline_run_id: str | None = None
    baseline_traces: int = 0
    """Head pairs that received a baseline trace."""
    head_pairs: int = 0


def _names(base: RunArtifact, head: RunArtifact) -> list[str]:
    """Metric names of the head run first, then those only in the base, each in run order."""
    head_names = list(head.metrics) or list(head.aggregates)
    base_names = list(base.metrics) or list(base.aggregates)
    return head_names + [name for name in base_names if name not in head_names]


@dataclass(frozen=True, slots=True)
class PairedValues:
    """One metric of two runs, ready for `compare_paired`: the per-case values of the shared
    cases (same order), or the `problem` that keeps the metric from being compared."""

    name: str
    type: MetricType | None
    direction: Direction | None
    critical: bool
    base_critical: bool
    base: tuple[float, ...] = ()
    head: tuple[float, ...] = ()
    base_only: int = 0
    head_only: int = 0
    notes: tuple[str, ...] = ()
    problem: str | None = None


def paired_values(
    name: str, base: RunArtifact, head: RunArtifact, stats: StatsConfig
) -> PairedValues:
    """Check that `name` is comparable between the runs and pair its cases by `case_id`."""
    base_definition = base.metrics.get(name)
    head_definition = head.metrics.get(name)
    definition = head_definition or base_definition
    # Critical on either side: a PR cannot switch its own gate off by editing the config (CI-03).
    base_critical = base_definition is not None and base_definition.critical
    critical = base_critical or (head_definition is not None and head_definition.critical)

    def unavailable(problem: str) -> PairedValues:
        return PairedValues(
            name=name,
            type=definition.type if definition else None,
            direction=definition.direction if definition else None,
            critical=critical,
            base_critical=base_critical,
            problem=problem,
        )

    for side, run, own in (("base", base, base_definition), ("head", head, head_definition)):
        if own is not None:
            continue
        if not run.metrics:
            return unavailable(
                f"the {side} run has no metric definitions (written before contracts 0.4.0)"
            )
        return unavailable(f"not in the {side} run")
    assert base_definition is not None
    assert head_definition is not None
    changed = [
        attribute
        for attribute in ("type", "direction")
        if getattr(base_definition, attribute) != getattr(head_definition, attribute)
    ]
    if changed:
        details = ", ".join(
            f"{attribute} {getattr(base_definition, attribute)} -> "
            f"{getattr(head_definition, attribute)}"
            for attribute in changed
        )
        return unavailable(f"not comparable: {details}")

    notes = []
    if base_definition.judge != head_definition.judge:
        notes.append("judge definition changed between the runs")
    if base_definition.kind != head_definition.kind:
        notes.append(f"kind changed: {base_definition.kind} -> {head_definition.kind}")
    if stats.method == "mcnemar" and head_definition.type != "binary":
        notes.append(
            "method mcnemar applies to binary metrics; "
            f"{head_definition.type} uses paired_bootstrap"
        )
    base_values = case_means(base.cases, name)
    head_values = case_means(head.cases, name)
    paired = sorted(base_values.keys() & head_values.keys())
    return PairedValues(
        name=name,
        type=head_definition.type,
        direction=head_definition.direction,
        critical=critical,
        base_critical=base_critical,
        base=tuple(base_values[case] for case in paired),
        head=tuple(head_values[case] for case in paired),
        base_only=len(base_values.keys() - head_values.keys()),
        head_only=len(head_values.keys() - base_values.keys()),
        notes=tuple(notes),
    )


def _compare_metric(
    name: str, base: RunArtifact, head: RunArtifact, stats: StatsConfig
) -> MetricResult:
    values = paired_values(name, base, head, stats)
    if values.problem is None:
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
            values = replace(values, problem=str(exc))
        else:
            return MetricResult(
                name=name,
                type=values.type,
                direction=values.direction,
                critical=values.critical,
                comparison=comparison,
                base_critical=values.base_critical,
                base_only=values.base_only,
                head_only=values.head_only,
                notes=values.notes,
            )
    return MetricResult(
        name=name,
        type=values.type,
        direction=values.direction,
        critical=values.critical,
        comparison=None,
        problem=values.problem,
        base_critical=values.base_critical,
    )


def compare_runs(base: RunArtifact, head: RunArtifact, stats: StatsConfig) -> RunComparison:
    """Compare every metric of both runs, pairing cases by `case_id` (STA-02)."""
    if base.suite != head.suite:
        msg = f"the runs belong to different suites: {base.suite!r} and {head.suite!r}"
        raise RunMismatchError(msg)
    traces = sum(1 for case in head.cases if case.baseline_trace_ref is not None)
    # Without a single reused trace the head ran live in all but name (ADR-0011 D5).
    hybrid = (
        head.mode is ExecutionMode.HYBRID and head.baseline_run_id == base.run_id and traces > 0
    )
    return RunComparison(
        base_mode=base.mode,
        head_mode=head.mode,
        hybrid=hybrid,
        head_baseline_run_id=head.baseline_run_id,
        baseline_traces=traces,
        head_pairs=len(head.cases),
        suite=head.suite,
        base_run_id=base.run_id,
        head_run_id=head.run_id,
        dataset_changed=base.dataset_hash != head.dataset_hash,
        stats=stats,
        metrics=[_compare_metric(name, base, head, stats) for name in _names(base, head)],
    )


def hybrid_note(comparison: RunComparison) -> str | None:
    """Says the head reused the traces of the base (RUN-11); `None` when it did not."""
    if not comparison.hybrid:
        return None
    return (
        f"hybrid comparison: the head reused the traces of base run {comparison.base_run_id}; "
        f"{comparison.baseline_traces} of {comparison.head_pairs} head pairs had a baseline trace"
    )


def other_baseline_note(comparison: RunComparison) -> str | None:
    """Warns that a `hybrid` head ran against another run than the base (ADR-0011 D5)."""
    if comparison.head_mode is not ExecutionMode.HYBRID or comparison.hybrid:
        return None
    other = comparison.head_baseline_run_id
    if other == comparison.base_run_id:
        return (
            f"the head ran in hybrid against base {comparison.base_run_id}, but no head pair "
            "received a baseline trace: it ran live in all but name, and the difference may be "
            "noise of the mode, not of the change"
        )
    which = f"run {other}" if other else "no recorded baseline"
    return (
        f"the head ran in hybrid against {which}, not against base {comparison.base_run_id}; "
        "the variance reduction of hybrid does not apply to this base"
    )


def mode_warning(comparison: RunComparison) -> str | None:
    """The warning `compare` prints on stderr about the execution modes, if any."""
    other = other_baseline_note(comparison)
    if other is not None:
        return other
    if comparison.hybrid or comparison.base_mode == comparison.head_mode:
        return None
    # RUN-06: a mode the target does not declare silently runs live; say it here.
    return (
        f"the runs used different execution modes (base {comparison.base_mode}, "
        f"head {comparison.head_mode}); the difference may be noise of the mode, "
        "not of the change"
    )


def comparison_notes(comparison: RunComparison) -> list[str]:
    """One line per problem, note, unpaired case count and `inconclusive` metric."""
    lines = [
        note
        for note in (hybrid_note(comparison), other_baseline_note(comparison))
        if note is not None
    ]
    for result in comparison.metrics:
        c = result.comparison
        if result.problem is not None:
            lines.append(f"{result.name}: {result.problem}")
            continue
        lines.extend(f"{result.name}: {note}" for note in result.notes)
        if result.base_only or result.head_only:
            lines.append(
                f"{result.name}: {result.base_only} case(s) only in base, "
                f"{result.head_only} only in head, left out of the pairing"
            )
        if c is not None and c.verdict == "inconclusive" and c.mde is not None:
            needed = (
                f"; about {c.required_n} cases would detect {c.min_effect:g}"
                if c.required_n is not None
                else ""
            )
            lines.append(
                f"{result.name}: inconclusive; detectable with n={c.n}: {c.mde:.4f}{needed}"
            )
    return lines
