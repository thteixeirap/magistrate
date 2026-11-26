"""`magistrate metrics ...`: the metric kinds available in the environment (MET-03)."""

import json
from typing import Annotated

import typer
from rich.console import Console

from magistrate.metrics.registry import KindInfo, MetricRegistry

__all__ = ["app"]

app = typer.Typer(
    name="metrics",
    help="Inspect the metric kinds available to suites.",
    no_args_is_help=True,
    add_completion=False,
)

_out = Console(markup=False, highlight=False, soft_wrap=True)


def _row(info: KindInfo) -> dict[str, object]:
    return {
        "kind": info.kind,
        "types": list(info.types),
        "default_type": info.default_type,
        "default_direction": info.default_direction,
        "distribution": info.distribution,
        "status": info.status,
    }


def _registry() -> MetricRegistry:
    """Seam for tests: the registry of the current environment."""
    return MetricRegistry()


@app.command(name="list")
def list_metrics(
    as_json: Annotated[
        bool, typer.Option("--json", help="Print one JSON array on stdout, and nothing else.")
    ] = False,
) -> None:
    """List built-in and plugin metric kinds, with their types, defaults and package.

    Loads every plugin; a plugin that fails to load or conflicts is listed with the reason.
    Always exits with 0.
    """
    infos = _registry().describe()
    if as_json:
        typer.echo(json.dumps([_row(info) for info in infos], ensure_ascii=False))
        return
    header = ("kind", "types", "default type", "direction", "package", "status")
    lines = [
        (
            info.kind,
            ",".join(info.types) or "-",
            info.default_type or "-",
            info.default_direction or "-",
            info.distribution,
            info.status,
        )
        for info in infos
    ]
    widths = [max(len(line[i]) for line in [header, *lines]) for i in range(len(header) - 1)]
    for line in [header, *lines]:
        cells = [cell.ljust(width) for cell, width in zip(line, widths, strict=False)]
        _out.print("  ".join([*cells, line[-1]]))
