"""The view both renderers consume: plain strings, unescaped (design D3)."""

from dataclasses import dataclass, field
from urllib.parse import urlsplit

from magistrate.compare import RunComparison, comparison_notes, hybrid_note
from magistrate.regressions import RegressedCase, top_regressions
from magistrate_contracts import CaseResult, RunArtifact, TraceRef

__all__ = [
    "CaseRow",
    "ComparisonRow",
    "ComparisonView",
    "MetricRow",
    "RegressionDelta",
    "RegressionRow",
    "ReportView",
    "TraceLink",
    "build_report",
    "case_status",
    "safe_url",
]

DEFAULT_MAX_CASES = 50
DEFAULT_MAX_REGRESSIONS = 5


@dataclass(frozen=True, slots=True)
class TraceLink:
    text: str
    """`system:id`."""
    url: str | None


@dataclass(frozen=True, slots=True)
class MetricRow:
    name: str
    critical: bool
    mean: str
    ci: str
    n: int
    score_errors: int


@dataclass(frozen=True, slots=True)
class ComparisonRow:
    name: str
    critical: bool
    base: str
    head: str
    delta: str
    ci: str
    n: str
    verdict: str
    mde: str
    method: str


@dataclass(frozen=True, slots=True)
class ComparisonView:
    base_run_id: str
    level: str
    dataset_changed: bool
    rows: list[ComparisonRow]
    notes: list[str]
    hybrid: str | None = None
    """Set when the head ran in `hybrid` against this base (RUN-11)."""


@dataclass(frozen=True, slots=True)
class CaseRow:
    case_id: str
    repetition: int
    status: str
    problem: bool
    scores: str
    details: list[str]
    latency: str
    trace: TraceLink | None


@dataclass(frozen=True, slots=True)
class RegressionDelta:
    name: str
    critical: bool
    base: str
    head: str
    delta: str


@dataclass(frozen=True, slots=True)
class RegressionRow:
    case_id: str
    deltas: list[RegressionDelta]
    base_trace: TraceLink | None
    head_trace: TraceLink | None
    diff: list[str]
    diff_cut: int


@dataclass(frozen=True, slots=True)
class ReportView:
    suite: str
    run_id: str
    created_at: str
    mode: str
    git: str
    derived_from: str | None
    totals: list[tuple[str, str]]
    metrics: list[MetricRow]
    comparison: ComparisonView | None
    cases: list[CaseRow]
    total_cases: int
    ci_level: str = "95"
    omitted: int = 0
    notes: list[str] = field(default_factory=list)
    regressions: list[RegressionRow] | None = None
    """The most regressed cases; `None` when the report has no such section."""
    regressions_total: int = 0
    """Cases that got worse, listed or not."""


def safe_url(url: str | None) -> str | None:
    """`url` when it is http(s), else `None`: a hand-edited run.json never links `javascript:`."""
    if url is None:
        return None
    parts = urlsplit(url)
    return url if parts.scheme in {"http", "https"} and parts.netloc else None


def _number(value: float | None, digits: int = 4) -> str:
    return "-" if value is None else f"{value:.{digits}f}"


def _signed(value: float | None) -> str:
    return "-" if value is None else f"{value:+.4f}"


def _interval(low: float | None, high: float | None) -> str:
    return "-" if low is None or high is None else f"[{low:.4f}, {high:.4f}]"


def case_status(result: CaseResult) -> str:
    """`ok`, `agent error` or the kind of the infrastructure error: the label of the report."""
    if result.infra_error is not None:
        return result.infra_error.kind or "infra error"
    if result.outcome is not None and result.outcome.error is not None:
        return "agent error"
    return "ok"


def _case_row(result: CaseResult) -> CaseRow:
    details = [f"{name}: {message}" for name, message in result.score_errors.items()]
    details += [
        f"{name}: {detail.rationale}"
        for name, detail in result.score_details.items()
        if detail.rationale
    ]
    outcome = result.outcome
    trace = None
    status = case_status(result)
    if result.infra_error is not None:
        details.insert(0, result.infra_error.detail)
    elif outcome is not None and outcome.error is not None:
        details.insert(0, f"{outcome.error.type}: {outcome.error.message}")
    if outcome is not None and outcome.trace_ref is not None:
        ref = outcome.trace_ref
        trace = TraceLink(f"{ref.system}:{ref.id}", safe_url(ref.url))
    scores = ", ".join(f"{name}={_number(score)}" for name, score in sorted(result.scores.items()))
    return CaseRow(
        case_id=result.case_id,
        repetition=result.repetition,
        status=status,
        problem=status != "ok" or bool(result.score_errors),
        scores=scores or "-",
        details=details,
        latency=f"{result.latency_ms:.0f} ms",
        trace=trace,
    )


def _trace_link(ref: TraceRef | None) -> TraceLink | None:
    return None if ref is None else TraceLink(f"{ref.system}:{ref.id}", safe_url(ref.url))


def _regression_row(case: RegressedCase) -> RegressionRow:
    return RegressionRow(
        case_id=case.case_id,
        deltas=[
            RegressionDelta(
                name=d.name,
                critical=d.critical,
                base=_number(d.base),
                head=_number(d.head),
                delta=_signed(d.delta),
            )
            for d in case.deltas
        ],
        base_trace=_trace_link(case.base_trace),
        head_trace=_trace_link(case.head_trace),
        diff=list(case.diff),
        diff_cut=case.diff_cut,
    )


def _comparison_view(comparison: RunComparison) -> ComparisonView:
    rows = []
    for result in comparison.metrics:
        c = result.comparison
        if c is None:
            rows.append(
                ComparisonRow(
                    result.name, result.critical, "-", "-", "-", "-", "-", "n/a", "-", "-"
                )
            )
            continue
        ci = "-" if c.ci is None else _interval(c.ci.low, c.ci.high)
        rows.append(
            ComparisonRow(
                name=result.name,
                critical=result.critical,
                base=_number(c.base_mean),
                head=_number(c.head_mean),
                delta=_signed(c.delta),
                ci=ci,
                n=str(c.n),
                verdict=c.verdict,
                mde=_number(c.mde),
                method=c.method,
            )
        )
    hybrid = hybrid_note(comparison)
    notes = [note for note in comparison_notes(comparison) if note != hybrid]
    if comparison.dataset_changed:
        notes.insert(0, "the dataset changed between the runs; only shared cases are paired")
    return ComparisonView(
        base_run_id=comparison.base_run_id,
        level=f"{comparison.stats.confidence * 100:g}",
        dataset_changed=comparison.dataset_changed,
        rows=rows,
        notes=notes,
        hybrid=hybrid,
    )


def build_report(
    run: RunArtifact,
    comparison: RunComparison | None = None,
    *,
    max_cases: int | None = DEFAULT_MAX_CASES,
    base: RunArtifact | None = None,
    max_regressions: int = DEFAULT_MAX_REGRESSIONS,
) -> ReportView:
    """`max_cases` limits the case list (problems first); `None` lists every case.

    With a `comparison` and its `base` run, the report lists up to `max_regressions` of the most
    regressed cases (RPT-05); 0 omits the section.
    """
    regressions = None
    regressions_total = 0
    if comparison is not None and base is not None and max_regressions > 0:
        listed = top_regressions(base, run, comparison, limit=max_regressions)
        regressions = [_regression_row(case) for case in listed.cases]
        regressions_total = listed.total
    metrics = []
    for name, aggregate in run.aggregates.items():
        definition = run.metrics.get(name)
        ci = "-" if aggregate.ci is None else _interval(aggregate.ci.low, aggregate.ci.high)
        metrics.append(
            MetricRow(
                name=name,
                critical=definition.critical if definition else False,
                mean=_number(aggregate.mean),
                ci=ci,
                n=aggregate.n,
                score_errors=sum(1 for case in run.cases if name in case.score_errors),
            )
        )
    rows = [_case_row(result) for result in run.cases]
    rows.sort(key=lambda row: (not row.problem, row.case_id, row.repetition))
    shown = rows if max_cases is None else rows[: max(0, max_cases)]
    git = " ".join(
        part
        for part in (
            run.git.branch if run.git else None,
            run.git.commit if run.git else None,
            f"PR #{run.git.pr}" if run.git and run.git.pr else None,
        )
        if part
    )
    return ReportView(
        suite=run.suite,
        run_id=run.run_id,
        created_at=run.created_at.isoformat(),
        mode=str(run.mode.value if hasattr(run.mode, "value") else run.mode),
        git=git,
        derived_from=run.derived_from,
        totals=[
            ("cost (USD)", f"{run.totals.cost_usd:.4f}"),
            ("duration", f"{run.totals.duration_s:.1f} s"),
            ("error rate", f"{run.totals.error_rate * 100:.1f}%"),
        ],
        metrics=metrics,
        comparison=_comparison_view(comparison) if comparison is not None else None,
        cases=shown,
        total_cases=len(rows),
        ci_level=next(
            (f"{a.ci.level * 100:g}" for a in run.aggregates.values() if a.ci is not None), "95"
        ),
        omitted=len(rows) - len(shown),
        regressions=regressions,
        regressions_total=regressions_total,
    )
