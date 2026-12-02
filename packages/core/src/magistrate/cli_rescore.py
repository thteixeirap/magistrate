"""`magistrate rescore`: score a stored run again, without calling the target (RSC-01, RSC-02)."""

import asyncio
import json
from pathlib import Path
from typing import Annotated

import typer

from magistrate.cli_run import (
    DEFAULT_RUNS_DIR,
    EXIT_INTERRUPTED,
    EXIT_USAGE,
    JudgeModeOption,
    _err,
    _fail,
    _metric_summary,
    _out,
    _print_metrics,
    _warn_score_errors,
)
from magistrate.datasets import DatasetError, load_suite
from magistrate.metrics.resolve import MetricConfigError
from magistrate.rescore import RescoreError, rescore_run
from magistrate.runs import RunNotFoundError, load_run, write_run

__all__ = ["rescore"]


def _names(values: list[str] | None) -> list[str] | None:
    """`None` when --metrics is absent; a given --metrics with no name raises a usage error."""
    if values is None:
        return None
    names = [name.strip() for value in values for name in value.split(",") if name.strip()]
    if not names:
        _err.print("error: --metrics names no metric; omit it to rescore every metric")
        raise typer.Exit(code=EXIT_USAGE)
    return names


def rescore(
    run: Annotated[
        str, typer.Argument(help="Run to rescore: a run.json, its directory or a run_id.")
    ],
    config: Annotated[
        Path,
        typer.Option("--config", "-c", help="Suite config to read.", show_default=True),
    ] = Path("magistrate.yaml"),
    metrics: Annotated[
        list[str] | None,
        typer.Option(
            "--metrics",
            help="Metrics of the config to rescore (comma-separated or repeated). Default: all.",
            show_default=False,
        ),
    ] = None,
    judge_mode: Annotated[
        JudgeModeOption | None,
        typer.Option(
            "--judge-mode",
            help="Override the mode of every builtin.judge metric.",
            case_sensitive=False,
            show_default=False,
        ),
    ] = None,
    out: Annotated[
        Path | None,
        typer.Option(
            "--out",
            "-o",
            help="Where to write run.json. Default: .magistrate/runs/<run_id>/run.json.",
            show_default=False,
        ),
    ] = None,
    as_json: Annotated[
        bool, typer.Option("--json", help="Print one JSON object on stdout, and nothing else.")
    ] = False,
    tag: Annotated[
        list[str] | None,
        typer.Option(
            "--tag",
            help="Same --tag as the source run (repeatable), so the dataset_hash matches.",
            show_default=False,
        ),
    ] = None,
) -> None:
    """Score the recorded outputs of a run with the metrics of the config; the target is not called.

    Writes a derived run (`derived_from` is the source run). Exits with 0 when it is written,
    even with scoring errors; 1 when the run, the config, the dataset or a metric cannot be
    used, the suite or dataset differ from the run, or --out exists; 2 on a usage error
    (unknown metric name).
    """
    if out is not None and out.exists():
        raise _fail(f"{out} already exists; run.json is never overwritten", ())
    try:
        suite = load_suite(config, tags=tuple(tag or ()))
    except DatasetError as exc:
        noun = "problem" if len(exc.issues) == 1 else "problems"
        raise _fail(f"{len(exc.issues)} {noun} found", tuple(map(str, exc.issues))) from None
    names = _names(metrics)
    available = [metric.name for metric in suite.config.metrics]
    unknown = [name for name in names or [] if name not in available]
    if unknown:
        _err.print(
            f"error: unknown metric(s) {', '.join(unknown)}; the config has: {', '.join(available)}"
        )
        raise typer.Exit(code=EXIT_USAGE)
    try:
        source = load_run(run)
    except RunNotFoundError as exc:
        raise _fail(str(exc), ()) from None
    try:
        result = asyncio.run(
            rescore_run(
                source,
                suite,
                metric_names=names,
                judge_mode=judge_mode.value if judge_mode is not None else None,
            )
        )
    except MetricConfigError as exc:
        noun = "problem" if len(exc.issues) == 1 else "problems"
        raise _fail(f"{len(exc.issues)} metric {noun} found", tuple(map(str, exc.issues))) from None
    except RescoreError as exc:
        raise _fail(str(exc), ()) from None
    except KeyboardInterrupt:
        _err.print("interrupted: no run.json written")
        raise typer.Exit(code=EXIT_INTERRUPTED) from None
    artifact = result.artifact

    path = out if out is not None else DEFAULT_RUNS_DIR / artifact.run_id / "run.json"
    try:
        write_run(path, artifact)
    except FileExistsError:
        raise _fail(f"{path} already exists; run.json is never overwritten", ()) from None

    _warn_score_errors(artifact, only=result.rescored)
    summary: dict[str, object] = {
        "run_id": artifact.run_id,
        "run_path": str(path),
        "derived_from": source.run_id,
        "results": len(artifact.cases),
        "rescored": list(result.rescored),
        "metrics": _metric_summary(artifact),
    }
    if as_json:
        typer.echo(json.dumps(summary, ensure_ascii=False))
        return
    _out.print(f"run_id        {summary['run_id']}")
    _out.print(f"run.json      {summary['run_path']}")
    _out.print(f"derived from  {source.run_id}")
    _out.print(f"results       {summary['results']}")
    _out.print(f"rescored      {', '.join(result.rescored)}")
    _print_metrics(_metric_summary(artifact))
