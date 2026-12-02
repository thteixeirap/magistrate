"""`magistrate report` (spec cli, "Relatório pela CLI")."""

from pathlib import Path

from typer.testing import CliRunner

from magistrate.cli import app
from magistrate.runs import write_run
from tests.report.helpers import case, chronicle, make
from tests.test_cli import plain

runner = CliRunner()
HEAD_ID = "01M8EM30PKJ6Q6ADRG6YM7K93F"
BASE_ID = "01M8EM31Q91XSQ9NGZPGQ48JPX"


def saved(tmp_path: Path) -> tuple[Path, Path]:
    head = tmp_path / "head" / "run.json"
    base = tmp_path / "base" / "run.json"
    write_run(head, make([case("a", trace=chronicle("task_01")), case("b")]))
    write_run(base, make([case("a"), case("b")], run_id=BASE_ID))
    return head, base


def test_markdown_to_stdout(tmp_path: Path) -> None:
    head, _ = saved(tmp_path)

    result = runner.invoke(app, ["report", str(head), "--format", "md"])

    assert result.exit_code == 0, result.output
    assert result.stdout.startswith("## Magistrate: demo")
    assert "[chronicle:task\\_01](http://localhost:3000/tasks/task_01)" in result.stdout


def test_html_to_a_file_leaves_stdout_empty(tmp_path: Path) -> None:
    head, _ = saved(tmp_path)
    out = tmp_path / "out" / "report.html"

    result = runner.invoke(app, ["report", str(head), "-f", "html", "-o", str(out)])
    again = runner.invoke(app, ["report", str(head), "-f", "html", "-o", str(out)])

    assert result.exit_code == 0, result.output
    assert result.stdout == ""
    assert out.read_text(encoding="utf-8").startswith("<!doctype html>")
    assert again.exit_code == 0  # a report is derived: it is replaced


def test_with_a_base(tmp_path: Path) -> None:
    head, base = saved(tmp_path)

    result = runner.invoke(app, ["report", str(head), "-f", "md", "--base", str(base)])

    assert result.exit_code == 0, result.output
    assert f"Comparison with `{BASE_ID}`" in result.stdout


def test_base_of_another_suite_fails(tmp_path: Path) -> None:
    head, _ = saved(tmp_path)
    other = tmp_path / "other" / "run.json"
    write_run(other, make([case("a")], run_id=BASE_ID, suite="other"))

    result = runner.invoke(app, ["report", str(head), "-f", "md", "--base", str(other)])

    assert result.exit_code == 1
    assert "different suites" in plain(result.stderr)


def test_format_is_required() -> None:
    result = runner.invoke(app, ["report", "whatever"])

    assert result.exit_code == 2


def test_missing_run(tmp_path: Path) -> None:
    result = runner.invoke(app, ["report", str(tmp_path / "nope.json"), "-f", "md"])

    assert result.exit_code == 1
    assert "no run found" in plain(result.stderr)


def test_end_to_end_with_the_example(tmp_path: Path) -> None:
    example = Path(__file__).resolve().parent.parent / "examples" / "simple-agent"
    out = tmp_path / "run.json"
    ran = runner.invoke(app, ["run", "-c", str(example / "magistrate.shell.yaml"), "-o", str(out)])
    assert ran.exit_code == 0, ran.output

    md = runner.invoke(app, ["report", str(out), "-f", "md"])
    html = runner.invoke(app, ["report", str(out), "-f", "html"])

    assert md.exit_code == 0
    assert html.exit_code == 0
    assert "### Metrics" in md.stdout
    assert html.stdout.count("<tr") > 50


def test_out_cannot_overwrite_a_run(tmp_path: Path) -> None:
    head, _ = saved(tmp_path)
    before = head.read_bytes()

    result = runner.invoke(app, ["report", str(head), "-f", "md", "-o", str(head)])

    assert result.exit_code == 1
    assert "never overwritten" in plain(result.stderr)
    assert head.read_bytes() == before


def test_out_that_cannot_be_written_exits_1(tmp_path: Path) -> None:
    head, _ = saved(tmp_path)

    result = runner.invoke(app, ["report", str(head), "-f", "md", "-o", str(tmp_path)])

    assert result.exit_code == 1
    assert "cannot write" in plain(result.stderr)


def test_config_without_base_is_ignored(tmp_path: Path) -> None:
    head, _ = saved(tmp_path)

    result = runner.invoke(
        app, ["report", str(head), "-f", "md", "-c", str(tmp_path / "missing.yaml")]
    )

    assert result.exit_code == 0, result.output


def regressed_pair(tmp_path: Path) -> tuple[Path, Path]:
    head = tmp_path / "head" / "run.json"
    base = tmp_path / "base" / "run.json"
    write_run(base, make([case(f"c{i}", score=1.0) for i in range(4)], run_id=BASE_ID))
    write_run(
        head,
        make([case(f"c{i}", score=0.1 * (i + 1)) for i in range(4)] + [], run_id=HEAD_ID),
    )
    return head, base


def test_max_regressions_limits_the_listed_cases(tmp_path: Path) -> None:
    head, base = regressed_pair(tmp_path)

    result = runner.invoke(
        app, ["report", str(head), "-f", "md", "--base", str(base), "--max-regressions", "2"]
    )

    assert result.exit_code == 0, result.output
    assert result.stdout.count("<details>") == 2
    assert "2 other case(s) also got worse." in result.stdout


def test_max_regressions_zero_omits_the_section(tmp_path: Path) -> None:
    head, base = regressed_pair(tmp_path)

    result = runner.invoke(
        app, ["report", str(head), "-f", "html", "--base", str(base), "--max-regressions", "0"]
    )

    assert result.exit_code == 0, result.output
    assert "Most regressed" not in result.stdout


def test_negative_max_regressions_is_a_usage_error(tmp_path: Path) -> None:
    head, base = regressed_pair(tmp_path)

    result = runner.invoke(
        app, ["report", str(head), "-f", "md", "--base", str(base), "--max-regressions", "-1"]
    )

    assert result.exit_code == 2
