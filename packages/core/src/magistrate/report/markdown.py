"""Markdown report for the PR comment (RPT-02, design D4, D5)."""

import html
import re
from urllib.parse import quote

from magistrate.report.model import RegressionRow, ReportView, TraceLink

__all__ = ["escape", "render_markdown"]

_MAX_TEXT = 200
_SPECIAL = re.compile(r"([\\`*_\[\]<>|&!#~])")
_URL_SAFE = ":/?#@!$&'*+,;=-._~%[]"


def escape(text: str, limit: int = _MAX_TEXT) -> str:
    """Text safe inside a table cell: one line, truncated, no Markdown or HTML left active."""
    one_line = " ".join(text.split())
    if len(one_line) > limit:
        one_line = one_line[: limit - 1] + "…"
    # A zero-width space after `@` keeps a mention in the target's text from notifying anyone.
    return _SPECIAL.sub(r"\\\1", one_line).replace("@", "@\u200b")


def _link(trace: TraceLink | None) -> str:
    if trace is None:
        return "-"
    if trace.url is None:
        return escape(trace.text)
    url = quote(trace.url, safe=_URL_SAFE)
    return f"[{escape(trace.text)}]({url})"


def _row(*cells: str) -> str:
    return "| " + " | ".join(cells) + " |"


def _fence(lines: list[str]) -> str:
    """A code fence one backtick longer than the longest run of backticks in `lines`."""
    longest = max((len(m) for line in lines for m in re.findall(r"`+", line)), default=0)
    return "`" * max(3, longest + 1)


def _regression(row: RegressionRow) -> list[str]:
    lines = [f"<details><summary>{html.escape(row.case_id)}</summary>", ""]
    for d in row.deltas:
        mark = " \\*" if d.critical else ""
        lines.append(f"- {escape(d.name)}{mark}: {d.base} -> {d.head} ({d.delta})")
    lines.append(f"- trace: base {_link(row.base_trace)} · head {_link(row.head_trace)}")
    diff = list(row.diff)
    if row.diff_cut:
        diff.append(f"... {row.diff_cut} more line(s) left out")
    if diff:
        fence = _fence(diff)
        lines += ["", f"{fence}diff", *diff, fence]
    lines += ["", "</details>"]
    return lines


def _regressions(view: ReportView) -> list[str]:
    assert view.regressions is not None
    lines = ["", "### Most regressed cases", ""]
    if not view.regressions:
        return [*lines, "No case regressed."]
    for row in view.regressions:
        lines += [*_regression(row), ""]
    others = view.regressions_total - len(view.regressions)
    if others > 0:
        lines.append(f"{others} other case(s) also got worse.")
    return lines


def render_markdown(view: ReportView) -> str:
    lines = [f"## Magistrate: {escape(view.suite)}", ""]
    lines.append(f"- run `{view.run_id}` · {view.created_at} · mode {escape(view.mode)}")
    if view.git:
        lines.append(f"- git: {escape(view.git)}")
    if view.derived_from:
        lines.append(f"- derived from `{view.derived_from}`")
    lines.append("- " + " · ".join(f"{name}: {value}" for name, value in view.totals))

    if view.comparison is not None:
        comparison = view.comparison
        lines += ["", f"### Comparison with `{comparison.base_run_id}`", ""]
        if comparison.hybrid is not None:
            lines += [f"**{escape(comparison.hybrid, 400)}**", ""]
        lines.append(
            _row(
                "metric",
                "base",
                "head",
                "delta",
                f"{comparison.level}% CI",
                "n",
                "verdict",
                "MDE",
                "method",
            )
        )
        lines.append(_row(*["---"] * 9))
        for row in comparison.rows:
            name = escape(row.name) + (" \\*" if row.critical else "")
            lines.append(
                _row(
                    name,
                    row.base,
                    row.head,
                    row.delta,
                    escape(row.ci),
                    row.n,
                    f"**{escape(row.verdict)}**",
                    row.mde,
                    escape(row.method),
                )
            )
        if any(row.critical for row in comparison.rows):
            lines += ["", "\\* critical metric"]
        if comparison.notes:
            lines.append("")
            lines += [f"- {escape(note, 400)}" for note in comparison.notes]
        if view.regressions is not None:
            lines += _regressions(view)

    lines += ["", "### Metrics", ""]
    lines.append(_row("metric", "mean", f"{view.ci_level}% CI", "n", "score errors"))
    lines.append(_row(*["---"] * 5))
    for metric in view.metrics:
        name = escape(metric.name) + (" \\*" if metric.critical else "")
        lines.append(_row(name, metric.mean, metric.ci, str(metric.n), str(metric.score_errors)))

    lines += ["", f"### Cases ({view.total_cases})", ""]
    lines.append(_row("case", "rep", "status", "scores", "trace", "details"))
    lines.append(_row(*["---"] * 6))
    for case in view.cases:
        lines.append(
            _row(
                escape(case.case_id),
                str(case.repetition),
                escape(case.status),
                escape(case.scores, 400),
                _link(case.trace),
                escape("; ".join(case.details)),
            )
        )
    if view.omitted:
        lines += ["", f"{view.omitted} more case(s) left out; the HTML report lists them all."]
    return "\n".join(lines) + "\n"
