"""`magistrate compare`: paired comparison of two runs, with a verdict per metric (UC-2)."""

import json
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console

from magistrate.compare import (
    MetricResult,
    RunComparison,
    RunMismatchError,
    compare_runs,
    comparison_notes,
    mode_warning,
)
from magistrate.datasets import DatasetError
from magistrate.datasets.config import load_config
from magistrate.runs import RunNotFoundError, load_run
from magistrate.stats.compare import seed_of
from magistrate_contracts import StatsConfig

__all__ = [
    "EXIT_REGRESSED",
    "compare",
    "comparison_json",
    "critical_regressions",
    "critical_uncompared",
]

EXIT_REGRESSED = 3
"""Exit code of `compare --fail-on-regression` when a critical metric regressed (CI-03)."""

_out = Console(markup=False, highlight=False, soft_wrap=True)
_err = Console(stderr=True, markup=False, highlight=False, soft_wrap=True)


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


def critical_regressions(comparison: RunComparison) -> list[str]:
    """Names of the critical metrics whose verdict is `regressed`: what fails the gate (CI-03)."""
    return [
        result.name
        for result in comparison.metrics
        if result.critical
        and result.comparison is not None
        and result.comparison.verdict == "regressed"
    ]


def critical_uncompared(comparison: RunComparison) -> list[str]:
    """Metrics critical in the base that the head cannot be compared on (removed, renamed,
    retyped): they also fail the gate, or a PR could dodge it by changing the metric."""
    return [
        result.name
        for result in comparison.metrics
        if result.base_critical and result.comparison is None
    ]


def comparison_json(comparison: RunComparison) -> dict[str, object]:
    stats = comparison.stats
    return {
        "suite": comparison.suite,
        "base_run_id": comparison.base_run_id,
        "head_run_id": comparison.head_run_id,
        "dataset_changed": comparison.dataset_changed,
        "hybrid": comparison.hybrid,
        "head_baseline_run_id": comparison.head_baseline_run_id,
        "stats": {
            "method": stats.method,
            "confidence": stats.confidence,
            "resamples": stats.resamples,
            "min_effect": stats.min_effect,
            "seed": seed_of(stats),
        },
        "metrics": [_metric_json(result) for result in comparison.metrics],
        "critical_regressions": critical_regressions(comparison),
        "critical_uncompared": critical_uncompared(comparison),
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
    warning = mode_warning(comparison)  # already on stderr: not repeated here
    lines = [line for line in comparison_notes(comparison) if line != warning]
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
    fail_on_regression: Annotated[
        bool,
        typer.Option(
            "--fail-on-regression",
            help=f"Exit with {EXIT_REGRESSED} when a critical metric regressed (the CI gate).",
        ),
    ] = False,
) -> None:
    """Compare two runs case by case and print a verdict per metric.

    Exits with 0 when the comparison is printed, whatever the verdicts; with
    --fail-on-regression, 3 when a critical metric regressed (or a metric critical in the
    base cannot be compared). Exits with 1 when a run or the
    config cannot be read, or the runs belong to different suites.
    """
    stats = StatsConfig()
    if config is not None:
        try:
            stats = load_config(config, check_dataset=False).config.stats
        except DatasetError as exc:
            _err.print(f"error: {exc}")
            raise typer.Exit(code=1) from None
    try:
        base_run, head_run = load_run(base), load_run(head)
        comparison = compare_runs(base_run, head_run, stats)
    except (RunNotFoundError, RunMismatchError) as exc:
        _err.print(f"error: {exc}")
        raise typer.Exit(code=1) from None
    warning = mode_warning(comparison)
    if warning is not None:
        _err.print(f"warning: {warning}")
    if as_json:
        typer.echo(json.dumps(comparison_json(comparison), ensure_ascii=False))
    else:
        _print_table(comparison)
    regressed = critical_regressions(comparison)
    uncompared = critical_uncompared(comparison)
    if fail_on_regression and (regressed or uncompared):
        if regressed:
            _err.print(f"gate failed: critical metric regressed: {', '.join(regressed)}")
        if uncompared:
            _err.print(f"gate failed: critical metric not compared: {', '.join(uncompared)}")
        raise typer.Exit(code=EXIT_REGRESSED)
