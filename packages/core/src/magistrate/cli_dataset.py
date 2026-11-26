"""`magistrate dataset ...`: dataset commands (`add|push|pull|diff` come with DVC, change 13)."""

import json
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console

from magistrate.datasets import DatasetError, Suite, load_suite

app = typer.Typer(
    name="dataset",
    help="Validate and inspect datasets.",
    no_args_is_help=True,
    add_completion=False,
)

# Issues contain `[case-id]`: markup off, so Rich does not read it as a style tag.
_out = Console(markup=False, highlight=False, soft_wrap=True)
_err = Console(stderr=True, markup=False, highlight=False, soft_wrap=True)


def _summary(suite: Suite) -> dict[str, str | int]:
    dataset = suite.dataset
    unique = {ref.path: ref.files for ref in dataset.refs}
    return {
        "suite": suite.config.suite,
        "dataset_path": dataset.path.relative_to(suite.root).as_posix(),
        "cases": len(dataset.cases),
        "refs": len(unique),
        "files": sum(unique.values()),
        "dataset_hash": dataset.hash,
    }


@app.command()
def validate(
    config: Annotated[
        Path,
        typer.Option("--config", "-c", help="Suite config to read.", show_default=True),
    ] = Path("magistrate.yaml"),
    as_json: Annotated[
        bool, typer.Option("--json", help="Print one JSON object on stdout, and nothing else.")
    ] = False,
) -> None:
    """Load the suite config and its dataset, then print the case count and the dataset hash.

    Exits with 1 when the config or the dataset has problems, listing all of them on stderr.
    """
    try:
        suite = load_suite(config)
    except DatasetError as exc:
        noun = "problem" if len(exc.issues) == 1 else "problems"
        _err.print(f"error: {len(exc.issues)} {noun} found")
        for issue in exc.issues:
            _err.print(f"  {issue}")
        raise typer.Exit(code=1) from None

    summary = _summary(suite)
    if as_json:
        typer.echo(json.dumps(summary, ensure_ascii=False))
        return
    _out.print(f"suite         {summary['suite']}")
    _out.print(f"dataset       {summary['dataset_path']}")
    _out.print(f"cases         {summary['cases']}")
    _out.print(f"refs          {summary['refs']} ({summary['files']} files)")
    _out.print(f"dataset_hash  {summary['dataset_hash']}")
