"""Standalone HTML report: one file, inline CSS, no script, no external resource (RPT-02)."""

from html import escape

from magistrate.report.model import CaseRow, RegressionRow, ReportView, TraceLink

__all__ = ["render_html"]

_CSS = """
body{font:14px/1.5 system-ui,sans-serif;margin:2rem auto;max-width:72rem;padding:0 1rem;
color:#1b1f24;background:#fff}
@media(prefers-color-scheme:dark){body{color:#e6e8eb;background:#14171a}
a{color:#7ab7ff}th{background:#20252a}td,th{border-color:#333b44}}
table{border-collapse:collapse;width:100%;margin:.5rem 0 1.5rem}
td,th{border:1px solid #d0d7de;padding:.25rem .5rem;text-align:left;vertical-align:top}
th{background:#f3f4f6}code{font-family:ui-monospace,monospace}
.num{text-align:right;font-variant-numeric:tabular-nums}
.regressed{color:#c62828;font-weight:600}.improved{color:#2e7d32;font-weight:600}
.problem td:nth-child(3){font-weight:600}
pre{overflow-x:auto;padding:.5rem;background:#f3f4f6;border:1px solid #d0d7de}
@media(prefers-color-scheme:dark){pre{background:#20252a;border-color:#333b44}}
.add{color:#2e7d32}.del{color:#c62828}
"""


def _e(text: object) -> str:
    return escape(str(text), quote=True)


def _link(trace: TraceLink | None) -> str:
    if trace is None:
        return "-"
    if trace.url is None:
        return _e(trace.text)
    return f'<a href="{_e(trace.url)}" rel="noopener noreferrer">{_e(trace.text)}</a>'


def _case(case: CaseRow) -> str:
    css = ' class="problem"' if case.problem else ""
    details = "<br>".join(_e(detail) for detail in case.details) or "-"
    return (
        f'<tr{css}><td>{_e(case.case_id)}</td><td class="num">{case.repetition}</td>'
        f"<td>{_e(case.status)}</td><td>{_e(case.scores)}</td>"
        f'<td class="num">{_e(case.latency)}</td><td>{_link(case.trace)}</td>'
        f"<td>{details}</td></tr>"
    )


def _diff_line(line: str) -> str:
    css = ""
    if line.startswith("+") and not line.startswith("+++"):
        css = "add"
    elif line.startswith("-") and not line.startswith("---"):
        css = "del"
    return f'<span class="{css}">{_e(line)}</span>' if css else _e(line)


def _regression(row: RegressionRow) -> list[str]:
    out = [f"<h3>{_e(row.case_id)}</h3><ul>"]
    for d in row.deltas:
        mark = " *" if d.critical else ""
        out.append(f"<li>{_e(d.name)}{mark}: {_e(d.base)} -&gt; {_e(d.head)} ({_e(d.delta)})</li>")
    out.append(f"<li>trace: base {_link(row.base_trace)} · head {_link(row.head_trace)}</li></ul>")
    diff = [_diff_line(line) for line in row.diff]
    if row.diff_cut:
        diff.append(_e(f"... {row.diff_cut} more line(s) left out"))
    if diff:
        out.append("<pre>" + "\n".join(diff) + "</pre>")
    return out


def _regressions(view: ReportView) -> list[str]:
    assert view.regressions is not None
    out = ["<h2>Most regressed cases</h2>"]
    if not view.regressions:
        return [*out, "<p>No case regressed.</p>"]
    for row in view.regressions:
        out.extend(_regression(row))
    others = view.regressions_total - len(view.regressions)
    if others > 0:
        out.append(f"<p>{others} other case(s) also got worse.</p>")
    return out


def render_html(view: ReportView) -> str:
    out = [
        "<!doctype html>",
        '<html lang="en"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        f"<title>Magistrate: {_e(view.suite)}</title><style>{_CSS}</style></head><body>",
        f"<h1>Magistrate: {_e(view.suite)}</h1>",
        f"<p>run <code>{_e(view.run_id)}</code> · {_e(view.created_at)} · mode {_e(view.mode)}",
    ]
    if view.git:
        out.append(f"<br>git: {_e(view.git)}")
    if view.derived_from:
        out.append(f"<br>derived from <code>{_e(view.derived_from)}</code>")
    out.append("<br>" + " · ".join(f"{_e(n)}: {_e(v)}" for n, v in view.totals) + "</p>")

    if view.comparison is not None:
        comparison = view.comparison
        out.append(f"<h2>Comparison with <code>{_e(comparison.base_run_id)}</code></h2>")
        if comparison.hybrid is not None:
            out.append(f"<p><strong>{_e(comparison.hybrid)}</strong></p>")
        out.append(
            "<table><tr><th>metric</th><th>base</th><th>head</th><th>delta</th>"
            f"<th>{_e(comparison.level)}% CI</th><th>n</th><th>verdict</th><th>MDE</th>"
            "<th>method</th></tr>"
        )
        for row in comparison.rows:
            name = _e(row.name) + (" *" if row.critical else "")
            verdict_class = row.verdict if row.verdict in {"regressed", "improved"} else ""
            out.append(
                f'<tr><td>{name}</td><td class="num">{_e(row.base)}</td>'
                f'<td class="num">{_e(row.head)}</td><td class="num">{_e(row.delta)}</td>'
                f'<td>{_e(row.ci)}</td><td class="num">{_e(row.n)}</td>'
                f'<td class="{verdict_class}">{_e(row.verdict)}</td>'
                f'<td class="num">{_e(row.mde)}</td><td>{_e(row.method)}</td></tr>'
            )
        out.append("</table>")
        if any(row.critical for row in comparison.rows):
            out.append("<p>* critical metric</p>")
        if comparison.notes:
            out.append("<ul>" + "".join(f"<li>{_e(note)}</li>" for note in comparison.notes))
            out.append("</ul>")
        if view.regressions is not None:
            out.extend(_regressions(view))

    out.append(
        "<h2>Metrics</h2><table><tr><th>metric</th><th>mean</th>"
        f"<th>{_e(view.ci_level)}% CI</th><th>n</th>"
        "<th>score errors</th></tr>"
    )
    for metric in view.metrics:
        name = _e(metric.name) + (" *" if metric.critical else "")
        out.append(
            f'<tr><td>{name}</td><td class="num">{_e(metric.mean)}</td>'
            f'<td>{_e(metric.ci)}</td><td class="num">{metric.n}</td>'
            f'<td class="num">{metric.score_errors}</td></tr>'
        )
    out.append(f"</table><h2>Cases ({view.total_cases})</h2>")
    out.append(
        "<table><tr><th>case</th><th>rep</th><th>status</th><th>scores</th><th>latency</th>"
        "<th>trace</th><th>details</th></tr>"
    )
    out.extend(_case(case) for case in view.cases)
    out.append("</table></body></html>")
    return "\n".join(out) + "\n"
