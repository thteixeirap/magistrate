"""The "most regressed cases" section of both reports (spec reports, RPT-05)."""

from magistrate.compare import compare_runs
from magistrate.report import build_report, render_html, render_markdown
from magistrate_contracts import RunArtifact, StatsConfig
from tests.test_regressions import BASE_ID, HEAD_ID, result, runs


def views(base: RunArtifact, head: RunArtifact, **kwargs: int) -> tuple[str, str]:
    comparison = compare_runs(base, head, StatsConfig())
    view = build_report(head, comparison, base=base, **kwargs)
    return render_markdown(view), render_html(view)


def worse(count: int) -> tuple[RunArtifact, RunArtifact]:
    names = [f"c{i}" for i in range(count)]
    return runs(
        [result(n, {"m": 1.0}, output={"v": 1}) for n in names] + [result("z", {"m": 0.0})],
        [result(n, {"m": 0.5 - 0.01 * i}, output={"v": 0}) for i, n in enumerate(names)]
        + [result("z", {"m": 0.0})],
    )


def test_diff_in_markdown_and_html() -> None:
    base, head = runs(
        [result("a", {"m": 1.0}, output={"answer": "42"}, trace="t1"), result("b", {"m": 0.0})],
        [result("a", {"m": 0.0}, output={"answer": "41"}, trace="t2"), result("b", {"m": 0.0})],
    )

    markdown, html = views(base, head)

    assert "### Most regressed cases" in markdown
    assert "<details><summary>a</summary>" in markdown
    assert '-  "answer": "42"' in markdown
    assert '+  "answer": "41"' in markdown
    assert "chronicle:t1" in markdown
    assert "<h2>Most regressed cases</h2>" in html
    assert '<span class="del">' in html
    assert '<span class="add">' in html


def test_default_limit_of_five_and_the_others() -> None:
    base, head = worse(8)

    markdown, html = views(base, head)

    assert markdown.count("<details>") == 5
    assert "3 other case(s) also got worse." in markdown
    assert "3 other case(s) also got worse." in html


def test_no_case_regressed() -> None:
    base, head = runs(
        [result("a", {"m": 0.0}), result("b", {"m": 1.0})],
        [result("a", {"m": 1.0}), result("b", {"m": 1.0})],
    )

    markdown, html = views(base, head)

    assert "No case regressed." in markdown
    assert "No case regressed." in html


def test_zero_omits_the_section() -> None:
    base, head = worse(3)

    markdown, html = views(base, head, max_regressions=0)

    assert "Most regressed" not in markdown
    assert "Most regressed" not in html


def test_without_a_base_run_there_is_no_section() -> None:
    base, head = worse(3)

    view = build_report(head, compare_runs(base, head, StatsConfig()))

    assert view.regressions is None


def test_backticks_and_html_in_the_output() -> None:
    base, head = runs(
        [result("a", {"m": 1.0}, output="fine"), result("b", {"m": 0.0})],
        [result("a", {"m": 0.0}, output="```\n<script>alert(1)</script>"), result("b", {"m": 0.0})],
    )

    markdown, html = views(base, head)

    assert "````diff" in markdown
    assert markdown.splitlines().count("````") == 1
    assert "<script>" not in html
    assert "&lt;script&gt;" in html
    assert "<script>" not in markdown.split("<summary>")[1].split("</summary>")[0]


def test_cut_diff_says_how_many_lines() -> None:
    base, head = runs(
        [
            result("a", {"m": 1.0}, output={f"k{i:03}": i for i in range(100)}),
            result("b", {"m": 0}),
        ],
        [
            result("a", {"m": 0.0}, output={f"k{i:03}": -i for i in range(100)}),
            result("b", {"m": 0}),
        ],
    )

    markdown, html = views(base, head)

    assert "more line(s) left out" in markdown
    assert "more line(s) left out" in html
    assert BASE_ID != HEAD_ID
