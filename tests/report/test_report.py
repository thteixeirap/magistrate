"""Markdown and HTML reports (spec reports)."""

import re
from dataclasses import replace

from hypothesis import given
from hypothesis import strategies as st

from magistrate.compare import compare_runs
from magistrate.report import build_report, render_html, render_markdown
from magistrate.report.markdown import escape
from magistrate.report.model import TraceLink, safe_url
from magistrate_contracts import (
    Aggregate,
    CaseError,
    ConfidenceInterval,
    ExecutionMode,
    RunArtifact,
    StatsConfig,
    TraceRef,
)
from tests.report.helpers import case, chronicle, make

URL = "http://localhost:3000/tasks/task_01"


def test_markdown_run_summary() -> None:
    text = render_markdown(build_report(make([case("a"), case("b", score=0.0)])))

    assert "## Magistrate: demo" in text
    assert "`01M8EM30PKJ6Q6ADRG6YM7K93F`" in text
    assert "cost (USD): 0.5000" in text
    assert "duration: 3.2 s" in text
    assert re.search(r"\| m \\\* \| 0\.5000 \| - \| 2 \| 0 \|", text)


def test_case_limit_lists_problems_first_and_counts_the_rest() -> None:
    cases = [case(f"c{i:02}") for i in range(80)]
    cases[70] = case("c70", infra="boom")

    text = render_markdown(build_report(make(cases), max_cases=50))
    rows = [line for line in text.splitlines() if line.startswith("| c") and "| rep |" not in line]

    assert len(rows) == 50
    assert rows[0].startswith("| c70 ")
    assert "30 more case(s) left out" in text


def test_html_lists_every_case() -> None:
    cases = [case(f"c{i:02}") for i in range(80)]

    text = render_html(build_report(make(cases), max_cases=None))

    assert text.count("<tr") == 80 + 3  # cases, two header rows and the metric row
    assert "left out" not in text


def test_hostile_text_is_escaped_in_both_formats() -> None:
    hostile = "a|b\n<img src=x onerror=alert(1)> [x](javascript:alert(1)) `c`"
    result = case("a", error=CaseError(type="boom", message=hostile))
    view = build_report(make([result]))

    markdown = render_markdown(view)
    html = render_html(view)

    row = next(line for line in markdown.splitlines() if line.startswith("| a "))
    assert len(re.split(r"(?<!\\)\|", row)) == 8  # 6 cells, plus the two outer edges
    assert not re.search(r"(?<!\\)[<>\[\]`]", row.split("| boom")[-1])
    assert "<img" not in html
    assert "&lt;img src=x onerror=alert(1)&gt;" in html


def test_html_is_standalone() -> None:
    result = case("a", trace=chronicle("task_01"))

    text = render_html(build_report(make([result])))

    assert "<script" not in text
    assert "src=" not in text
    assert re.findall(r'href="([^"]*)"', text) == [URL]


def test_trace_ref_with_url_is_a_link() -> None:
    view = build_report(make([case("a", trace=chronicle("task_01"))]))

    assert f"[chronicle:task\\_01]({URL})" in render_markdown(view)
    assert f'<a href="{URL}"' in render_html(view)


def test_trace_ref_without_url_is_plain_text() -> None:
    view = build_report(make([case("a", trace=chronicle("task_01", url=None))]))

    markdown = render_markdown(view)
    html = render_html(view)

    assert "chronicle:task\\_01" in markdown
    assert "](" not in markdown
    assert "chronicle:task_01" in html
    assert "<a " not in html


def test_missing_trace_ref_is_a_dash() -> None:
    row = next(
        line
        for line in render_markdown(build_report(make([case("a")]))).splitlines()
        if line.startswith("| a ")
    )

    assert re.split(r" \| ", row)[4] == "-"


def test_a_url_that_is_not_http_is_never_linked() -> None:
    assert safe_url("javascript:alert(1)") is None
    assert safe_url("file:///etc/passwd") is None
    assert safe_url("https://example.com/x") == "https://example.com/x"
    assert safe_url(None) is None


def test_parentheses_in_a_url_do_not_close_the_markdown_link() -> None:
    trace = chronicle("t", url="http://x/a)b(c")

    text = render_markdown(build_report(make([case("a", trace=trace)])))

    assert "(http://x/a%29b%28c)" in text


def test_comparison_section() -> None:
    base = make([case(f"c{i}", score=1.0) for i in range(30)], run_id="01M8EM31Q91XSQ9NGZPGQ48JPX")
    head = make([case(f"c{i}", score=0.0 if i < 12 else 1.0) for i in range(30)])
    comparison = compare_runs(base, head, StatsConfig())

    text = render_markdown(build_report(head, comparison))
    html = render_html(build_report(head, comparison))

    assert "### Comparison with `01M8EM31Q91XSQ9NGZPGQ48JPX`" in text
    row = next(line for line in text.splitlines() if line.startswith("| m "))
    assert "**regressed**" in row
    assert "mcnemar" in row
    assert 'class="regressed"' in html


def test_rationale_and_score_errors_show_in_details() -> None:
    view = build_report(
        make([case("a", rationale="clear answer"), case("b", score_error="judge failed")])
    )

    html = render_html(view)

    assert "m: clear answer" in html
    assert "m: judge failed" in html


@given(st.text())
def test_escaped_text_has_no_active_markdown(text: str) -> None:
    escaped = escape(text)

    assert "\n" not in escaped
    assert "\r" not in escaped
    # With every backslash pair (an escaped character) removed, nothing active is left.
    assert not re.search(r"[|<>\[\]`*_]", re.sub(r"\\.", "", escaped))


def test_a_mention_in_target_text_does_not_notify() -> None:
    result = case("a", error=CaseError(type="boom", message="ping @org/team"))

    text = render_markdown(build_report(make([result])))

    assert "@org" not in text
    assert "@​org" in text


def test_control_characters_in_a_url_cannot_split_the_table_row() -> None:
    # The contract forbids whitespace in `url`, but a renderer must not rely on it.
    view = build_report(make([case("a")]))
    hostile = TraceLink("t", "https://x.example/a\n| injected |`[x]")
    view = replace(view, cases=[replace(view.cases[0], trace=hostile)])

    text = render_markdown(view)

    row = next(line for line in text.splitlines() if line.startswith("| a "))
    assert "%0A" in row
    assert "`" not in row.split("](")[1]
    assert len(re.split(r"(?<!\\)\|", row)) == 8


def test_ci_level_comes_from_the_run() -> None:
    aggregate = Aggregate(n=1, mean=0.5, ci=ConfidenceInterval(low=0.1, high=0.9, level=0.9))
    run = make([case("a")]).model_copy(update={"aggregates": {"m": aggregate}})

    view = build_report(run)

    assert "90% CI" in render_markdown(view)
    assert "90% CI" in render_html(view)


def hybrid_pair(*, baseline_run_id: str | None) -> tuple[RunArtifact, RunArtifact]:
    base_id = "01M8EM31Q91XSQ9NGZPGQ48JPX"
    base = make([case(f"c{i}") for i in range(4)], run_id=base_id)
    trace = TraceRef(system="chronicle", id="t")
    cases = [
        case(f"c{i}").model_copy(update={"baseline_trace_ref": trace if i < 3 else None})
        for i in range(4)
    ]
    head = make(cases).model_copy(
        update={"mode": ExecutionMode.HYBRID, "baseline_run_id": baseline_run_id}
    )
    return base, head


def test_hybrid_comparison_is_marked_in_markdown_and_html() -> None:
    base, head = hybrid_pair(baseline_run_id="01M8EM31Q91XSQ9NGZPGQ48JPX")
    view = build_report(head, compare_runs(base, head, StatsConfig()))

    text = render_markdown(view)
    html = render_html(view)

    for output in (text, html):
        assert "hybrid comparison" in output
        assert "01M8EM31Q91XSQ9NGZPGQ48JPX" in output
        assert "3 of 4 head pairs had a baseline trace" in output
    assert text.count("hybrid comparison") == 1


def test_hybrid_against_another_run_is_said_in_the_notes() -> None:
    base, head = hybrid_pair(baseline_run_id="01M8EM32Q91XSQ9NGZPGQ48JPX")
    view = build_report(head, compare_runs(base, head, StatsConfig()))

    text = render_markdown(view)

    assert "hybrid comparison" not in text
    assert "ran in hybrid against run 01M8EM32Q91XSQ9NGZPGQ48JPX, not against base" in text


def test_live_comparison_does_not_mention_hybrid() -> None:
    base = make([case("c0")], run_id="01M8EM31Q91XSQ9NGZPGQ48JPX")
    head = make([case("c0")])
    view = build_report(head, compare_runs(base, head, StatsConfig()))

    assert "hybrid" not in render_markdown(view)
    assert "hybrid" not in render_html(view)
