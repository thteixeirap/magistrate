"""`magistrate estimate`: how many cases, how much power and what it costs (STA-08, PRD §9)."""

import json
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console

from magistrate.datasets import DatasetError
from magistrate.datasets.config import load_config
from magistrate.estimate import MetricPlan, Plan, PlanError, PlanUsageError, plan
from magistrate.runs import RunNotFoundError, load_run
from magistrate.stats.power import POWER
from magistrate_contracts import StatsConfig

__all__ = ["estimate", "plan_json"]

_out = Console(markup=False, highlight=False, soft_wrap=True)
_err = Console(stderr=True, markup=False, highlight=False, soft_wrap=True)


def _round(value: float | None, digits: int = 6) -> float | None:
    return None if value is None else round(value, digits)


def _metric_json(metric: MetricPlan) -> dict[str, object]:
    projection = metric.projection
    return {
        "name": metric.name,
        "type": metric.type,
        "direction": metric.direction,
        "source": metric.source,
        "problem": metric.problem,
        "model": None if metric.source is None else ("binary" if metric.binary else "continuous"),
        "noise": _round(metric.noise),
        "sd": _round(metric.sd),
        "reference_n": metric.reference_n,
        "power_at_reference": _round(metric.power_at_reference),
        "mde": _round(metric.mde),
        "required_n": metric.required_n,
        "undetectable": metric.undetectable,
        "curve": [{"n": point.n, "power": _round(point.power)} for point in metric.curve],
        "projection": None
        if projection is None
        else {
            "n": projection.n,
            "runs": projection.runs,
            "cost_usd": _round(projection.cost_usd),
            "duration_s": _round(projection.duration_s, 3),
            "total_cost_usd": _round(projection.total_cost_usd),
            "total_duration_s": _round(projection.total_duration_s, 3),
        },
        "warnings": list(metric.warnings),
    }


def plan_json(result: Plan) -> dict[str, object]:
    return {
        "suite": result.suite,
        "runs": result.runs,
        "effect": result.effect,
        "power": result.power,
        "variants": result.variants,
        "confidence": result.confidence,
        "assumption": result.assumption,
        "metrics": [_metric_json(metric) for metric in result.metrics],
    }


def _print_table(result: Plan) -> None:
    _out.print(f"suite    {result.suite}")
    _out.print(f"runs     {', '.join(result.runs)}")
    _out.print(
        f"effect   {result.effect:g}   power {result.power:g}   "
        f"level {result.confidence * 100:.2f}%   variants {result.variants}"
    )
    for metric in result.metrics:
        _out.print("")
        if metric.problem is not None:
            _out.print(f"{metric.name}: no plan ({metric.problem})")
            continue
        model = "McNemar" if metric.binary else "paired t"
        _out.print(f"{metric.name}  [{metric.source}, {model}]")
        _out.print(
            f"  reference n {metric.reference_n}: power {metric.power_at_reference:.2f}, "
            f"MDE {metric.mde:.4f}"
            if metric.mde is not None
            else f"  reference n {metric.reference_n}: power {metric.power_at_reference:.2f}"
        )
        if metric.required_n is None:
            _out.print(f"  required n: - ({metric.undetectable})")
        else:
            _out.print(f"  required n: {metric.required_n}")
        _out.print("  power curve: " + "  ".join(f"{p.n}:{p.power:.2f}" for p in metric.curve))
        projection = metric.projection
        if projection is not None:
            _out.print(
                f"  one run of {projection.n} cases: US$ {projection.cost_usd:.2f}, "
                f"{projection.duration_s:.0f} s; {projection.runs} runs: "
                f"US$ {projection.total_cost_usd:.2f}, {projection.total_duration_s:.0f} s"
            )
        for warning in metric.warnings:
            _out.print(f"  warning: {warning}")
    _out.print("")
    _out.print(f"note: {result.assumption}")


def estimate(
    runs: Annotated[
        list[str],
        typer.Argument(
            help="Reference runs of the suite: run.json path, its directory or run_id. "
            "Two or more give the paired estimate.",
            show_default=False,
        ),
    ],
    effect: Annotated[
        float | None,
        typer.Option(
            "--effect",
            help="Effect to detect, in the units of the metric. Default: `stats.min_effect`.",
            show_default=False,
        ),
    ] = None,
    metric: Annotated[
        list[str] | None,
        typer.Option(
            "--metric", help="Metric to plan; repeatable. Default: all.", show_default=False
        ),
    ] = None,
    power: Annotated[float, typer.Option("--power", help="Target power, between 0 and 1.")] = POWER,
    variants: Annotated[
        int, typer.Option("--variants", help="Variants of the A/B to plan for (Holm level).")
    ] = 2,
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
    """Plan how many cases detect an effect, and what a run of that size costs.

    Exits with 0 when the plan is printed; 1 when a run or the config cannot be read, the runs
    are of different suites or a requested metric does not exist; 2 on a usage error (no
    positive effect, power outside (0, 1), fewer than 2 variants).
    """
    stats = StatsConfig()
    if config is not None:
        try:
            stats = load_config(config, check_dataset=False).config.stats
        except DatasetError as exc:
            _err.print(f"error: {exc}")
            raise typer.Exit(code=1) from None
    planned_effect = effect if effect is not None else float(stats.min_effect)
    try:
        if planned_effect <= 0:
            msg = "give --effect (or a config with a positive `stats.min_effect`)"
            raise PlanUsageError(msg)
        if not 0 < power < 1:
            msg = "the power must be between 0 and 1"
            raise PlanUsageError(msg)
        if variants < 2:
            msg = "--variants must be at least 2"
            raise PlanUsageError(msg)
    except PlanUsageError as exc:
        _err.print(f"error: {exc}")
        raise typer.Exit(code=2) from None
    try:
        loaded = [load_run(reference) for reference in runs]
        result = plan(
            loaded,
            effect=planned_effect,
            power=power,
            variants=variants,
            stats=stats,
            metrics=metric or None,
        )
    except PlanUsageError as exc:
        _err.print(f"error: {exc}")
        raise typer.Exit(code=2) from None
    except (RunNotFoundError, PlanError) as exc:
        _err.print(f"error: {exc}")
        raise typer.Exit(code=1) from None
    if as_json:
        typer.echo(json.dumps(plan_json(result), ensure_ascii=False))
    else:
        _print_table(result)
