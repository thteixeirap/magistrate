"""`magistrate report`: Markdown or HTML report of a run, optionally against a base (RPT-02)."""

from enum import StrEnum
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console

from magistrate.compare import RunMismatchError, compare_runs
from magistrate.datasets import DatasetError
from magistrate.datasets.config import load_config
from magistrate.report import build_report, render_html, render_markdown
from magistrate.report.model import DEFAULT_MAX_CASES
from magistrate.runs import RunNotFoundError, load_run
from magistrate_contracts import StatsConfig

__all__ = ["report"]

_err = Console(stderr=True, markup=False, highlight=False, soft_wrap=True)


class ReportFormat(StrEnum):
    md = "md"
    html = "html"


def report(
    run: Annotated[str, typer.Argument(help="Run: run.json path, its directory or run_id.")],
    report_format: Annotated[
        ReportFormat,
        typer.Option("--format", "-f", help="Report format: md or html.", case_sensitive=False),
    ],
    base: Annotated[
        str | None,
        typer.Option("--base", help="Base run to compare with: path, directory or run_id."),
    ] = None,
    config: Annotated[
        Path | None,
        typer.Option(
            "--config",
            "-c",
            help="Suite config whose `stats` section the comparison uses. Default: the defaults.",
            show_default=False,
        ),
    ] = None,
    max_cases: Annotated[
        int,
        typer.Option(
            "--max-cases", min=0, help="Cases listed in the Markdown report (problems first)."
        ),
    ] = DEFAULT_MAX_CASES,
    out: Annotated[
        Path | None,
        typer.Option("--out", "-o", help="Write the report here (replaced if it exists)."),
    ] = None,
) -> None:
    """Write the report of a run, to stdout or to --out.

    The Markdown report lists at most --max-cases cases; the HTML report lists all of them.
    Exits with 0 when the report is written; 1 when a run or the config cannot be read, or the
    base belongs to another suite.
    """
    stats = StatsConfig()
    try:
        if config is not None:
            stats = load_config(config, check_dataset=False).config.stats
        head = load_run(run)
        comparison = None
        if base is not None:
            comparison = compare_runs(load_run(base), head, stats)
    except (DatasetError, RunNotFoundError, RunMismatchError) as exc:
        _err.print(f"error: {exc}")
        raise typer.Exit(code=1) from None

    if report_format is ReportFormat.md:
        text = render_markdown(build_report(head, comparison, max_cases=max_cases))
    else:
        text = render_html(build_report(head, comparison, max_cases=None))
    if out is None:
        typer.echo(text, nl=False)
        return
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
