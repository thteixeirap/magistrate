"""`magistrate compare`: paired comparison of two runs, with a verdict per metric (UC-2)."""

import json
from pathlib import Path
from typing import Annotated

import typer
from pydantic import ValidationError
from rich.console import Console

from magistrate.cli_run import DEFAULT_RUNS_DIR
from magistrate.compare import MetricResult, RunComparison, RunMismatchError, compare_runs
from magistrate.datasets import DatasetError
from magistrate.datasets.config import load_config
from magistrate.stats.compare import seed_of
from magistrate_contracts import RunArtifact, StatsConfig

__all__ = ["compare", "comparison_json", "resolve_run"]

_out = Console(markup=False, highlight=False, soft_wrap=True)
_err = Console(stderr=True, markup=False, highlight=False, soft_wrap=True)


class RunNotFoundError(ValueError):
    pass


def resolve_run(reference: str, runs_dir: Path = DEFAULT_RUNS_DIR) -> Path:
    """A `run.json` path, a directory holding one, or a `run_id` under `.magistrate/runs`."""
    path = Path(reference)
    if path.is_file():
        return path
    if path.is_dir() and (path / "run.json").is_file():
        return path / "run.json"
    by_id = runs_dir / reference / "run.json"
    if by_id.is_file():
        return by_id
    msg = f"no run found at {reference!r} (a run.json file, its directory or a run_id)"
    raise RunNotFoundError(msg)


def _load(reference: str) -> RunArtifact:
    path = resolve_run(reference)
    try:
        data = path.read_bytes()
    except OSError as exc:
        msg = f"cannot read {path}: {exc.strerror or exc}"
        raise RunNotFoundError(msg) from None
    try:
        return RunArtifact.model_validate_json(data)
    except ValidationError as exc:
        msg = f"{path} is not a valid run.json: {exc.error_count()} problem(s)\n{exc}"
        raise RunNotFoundError(msg) from None


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 6)


def _metric_json(result: MetricResult) -> dict[str, object]:
    data: dict[str, object] = {
        "name": result.name,
        "type": result.type,
        "direction": result.direction,
        "critical": result.critical,
        "problem": result.problem,
        "notes": list(result.notes),
        "base_only": result.base_only,
        "head_only": result.head_only,
    }
    comparison = result.comparison
    if comparison is None:
        data["verdict"] = None
        return data
    data |= {
        "verdict": comparison.verdict,
        "method": comparison.method,
        "n": comparison.n,
        "base_mean": _round(comparison.base_mean),
        "head_mean": _round(comparison.head_mean),
        "delta": _round(comparison.delta),
        "ci": None
        if comparison.ci is None
        else {
            "low": _round(comparison.ci.low),
            "high": _round(comparison.ci.high),
            "level": comparison.confidence,
        },
        "p_value": comparison.p_value,
        "mde": _round(comparison.mde),
        "required_n": comparison.required_n,
        "min_effect": comparison.min_effect,
    }
    if comparison.counts is not None:
        data["counts"] = {
            "both": comparison.counts.both,
            "base_only": comparison.counts.base_only,
            "head_only": comparison.counts.head_only,
            "neither": comparison.counts.neither,
        }
    return data


def comparison_json(comparison: RunComparison) -> dict[str, object]:
    stats = comparison.stats
    return {
        "suite": comparison.suite,
        "base_run_id": comparison.base_run_id,
        "head_run_id": comparison.head_run_id,
        "dataset_changed": comparison.dataset_changed,
        "stats": {
            "method": stats.method,
            "confidence": stats.confidence,
            "resamples": stats.resamples,
            "min_effect": stats.min_effect,
            "seed": seed_of(stats),
        },
        "metrics": [_metric_json(result) for result in comparison.metrics],
    }


def _number(value: float | None, digits: int = 4) -> str:
    return "-" if value is None else f"{value:.{digits}f}"


def _signed(value: float | None) -> str:
    return "-" if value is None else f"{value:+.4f}"


def _print_table(comparison: RunComparison) -> None:
    _out.print(f"suite   {comparison.suite}")
    _out.print(f"base    {comparison.base_run_id}")
    _out.print(f"head    {comparison.head_run_id}")
    if comparison.dataset_changed:
        _out.print("note    the dataset changed between the runs; only shared cases are paired")
    level = f"{comparison.stats.confidence * 100:g}"
    header = (
        f"{'metric':<20} {'base':>8} {'head':>8} {'delta':>9} {f'{level}% CI':>21} "
        f"{'n':>4} {'verdict':<12} {'MDE':>7}  method"
    )
    _out.print("")
    _out.print(header)
    for result in comparison.metrics:
        name = result.name + (" *" if result.critical else "")
        c = result.comparison
        if c is None:
            _out.print(f"{name:<20} {'-':>8} {'-':>8} {'-':>9} {'-':>21} {'-':>4} {'n/a':<12}")
            continue
        ci = "-" if c.ci is None else f"[{c.ci.low:+.4f}, {c.ci.high:+.4f}]"
        _out.print(
            f"{name:<20} {_number(c.base_mean):>8} {_number(c.head_mean):>8} "
            f"{_signed(c.delta):>9} {ci:>21} {c.n:>4} {c.verdict:<12} "
            f"{_number(c.mde):>7}  {c.method}"
        )
    _print_notes(comparison)


def _print_notes(comparison: RunComparison) -> None:
    lines = []
    for result in comparison.metrics:
        c = result.comparison
        if result.problem is not None:
            lines.append(f"{result.name}: {result.problem}")
            continue
        lines.extend(f"{result.name}: {note}" for note in result.notes)
        if result.base_only or result.head_only:
            lines.append(
                f"{result.name}: {result.base_only} case(s) only in base, "
                f"{result.head_only} only in head, left out of the pairing"
            )
        if c is not None and c.verdict == "inconclusive" and c.mde is not None:
            needed = (
                f"; about {c.required_n} cases would detect {c.min_effect:g}"
                if c.required_n is not None
                else ""
            )
            lines.append(
                f"{result.name}: inconclusive; detectable with n={c.n}: {c.mde:.4f}{needed}"
            )
    if any(result.critical for result in comparison.metrics):
        lines.append("* critical metric")
    if lines:
        _out.print("")
        for line in lines:
            _out.print(line)


def compare(
    base: Annotated[str, typer.Argument(help="Base run: run.json path, its directory or run_id.")],
    head: Annotated[str, typer.Argument(help="Head run: run.json path, its directory or run_id.")],
    config: Annotated[
        Path | None,
        typer.Option(
            "--config",
            "-c",
            help="Suite config whose `stats` section to use. Default: the stats defaults.",
            show_default=False,
        ),
    ] = None,
    as_json: Annotated[
        bool, typer.Option("--json", help="Print one JSON object on stdout, and nothing else.")
    ] = False,
) -> None:
    """Compare two runs case by case and print a verdict per metric.

    Exits with 0 when the comparison is printed, whatever the verdicts (failing the check is
    the gate's job); 1 when a run or the config cannot be read, or the runs belong to
    different suites.
    """
    stats = StatsConfig()
    if config is not None:
        try:
            stats = load_config(config, check_dataset=False).config.stats
        except DatasetError as exc:
            _err.print(f"error: {exc}")
            raise typer.Exit(code=1) from None
    try:
        comparison = compare_runs(_load(base), _load(head), stats)
    except (RunNotFoundError, RunMismatchError) as exc:
        _err.print(f"error: {exc}")
        raise typer.Exit(code=1) from None
    if as_json:
        typer.echo(json.dumps(comparison_json(comparison), ensure_ascii=False))
        return
    _print_table(comparison)
