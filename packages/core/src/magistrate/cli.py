"""Command-line entry point for Magistrate."""

from importlib.metadata import version
from typing import Annotated

import typer
from rich.console import Console

from magistrate import (
    cli_ab,
    cli_compare,
    cli_dataset,
    cli_estimate,
    cli_github,
    cli_judge,
    cli_metrics,
    cli_report,
    cli_rescore,
    cli_run,
)

app = typer.Typer(
    name="magistrate",
    help="Eval and regression CI for AI agents.",
    no_args_is_help=True,
    add_completion=False,
)

app.add_typer(cli_dataset.app)
app.add_typer(cli_metrics.app)
app.add_typer(cli_github.app)
app.add_typer(cli_judge.app)
app.command(name="run")(cli_run.run)
app.command(name="compare")(cli_compare.compare)
app.command(name="ab")(cli_ab.ab)
app.command(name="estimate")(cli_estimate.estimate)
app.command(name="report")(cli_report.report)
app.command(name="rescore")(cli_rescore.rescore)

_console = Console()


def _print_version(value: bool) -> None:
    if not value:
        return
    _console.print(f"magistrate {version('magistrate')}", highlight=False)
    _console.print(f"magistrate-contracts {version('magistrate-contracts')}", highlight=False)
    raise typer.Exit


@app.callback()
def main(
    _version: Annotated[
        bool,
        typer.Option(
            "--version",
            help="Show the installed magistrate and magistrate-contracts versions and exit.",
            callback=_print_version,
            is_eager=True,
        ),
    ] = False,
) -> None:
    """Eval and regression CI for AI agents."""
