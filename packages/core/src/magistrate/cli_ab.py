"""`magistrate ab`: N variants of the same suite, Holm-corrected per metric (UC-4, STA-07)."""

import json
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console

from magistrate.ab import (
    MetricVariants,
    PairResult,
    Variant,
    VariantComparison,
    VariantError,
    compare_variants,
)
from magistrate.datasets import DatasetError
from magistrate.datasets.config import load_config
from magistrate.runs import RunNotFoundError, load_run
from magistrate.stats.compare import seed_of
from magistrate_contracts import StatsConfig

__all__ = ["ab", "ab_json", "parse_variant"]

_out = Console(markup=False, highlight=False, soft_wrap=True)
_err = Console(stderr=True, markup=False, highlight=False, soft_wrap=True)


def parse_variant(argument: str) -> tuple[str | None, str]:
    """Split `[label=]run`; the `=` is a separator only when the left side has no `/`."""
    label, separator, reference = argument.partition("=")
    if separator and label and "/" not in label and reference:
        return label, reference
    return None, argument


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 6)


def _pair_json(pair: PairResult) -> dict[str, object]:
    c = pair.comparison
    return {
        "base": pair.base,
        "head": pair.head,
        "verdict": pair.verdict,
        "problem": pair.problem,
        "method": None if c is None else c.method,
        "n": None if c is None else c.n,
        "delta": None if c is None else _round(c.delta),
        "ci": None
        if c is None or c.ci is None
        else {"low": _round(c.ci.low), "high": _round(c.ci.high), "level": pair.level},
        "p_value": pair.p_value,
        "p_holm": pair.p_holm,
        "mde": None if c is None else _round(c.mde),
        "required_n": None if c is None else c.required_n,
        "base_only": pair.base_only,
        "head_only": pair.head_only,
        "notes": list(pair.notes),
    }


def _metric_json(metric: MetricVariants) -> dict[str, object]:
    return {
        "name": metric.name,
        "type": metric.type,
        "direction": metric.direction,
        "critical": metric.critical,
        "family_size": metric.family_size,
        "means": {label: _round(mean) for label, mean in metric.means.items()},
        "pairs": [_pair_json(pair) for pair in metric.pairs],
    }


def ab_json(result: VariantComparison) -> dict[str, object]:
    stats = result.stats
    return {
        "suite": result.suite,
        "dataset_changed": result.dataset_changed,
        "variants": [
            {"label": variant.label, "run_id": variant.run.run_id} for variant in result.variants
        ],
        "stats": {
            "method": stats.method,
            "confidence": stats.confidence,
            "resamples": stats.resamples,
            "min_effect": stats.min_effect,
            "seed": seed_of(stats),
        },
        "decision_metric": result.decision_metric,
        "metrics": [_metric_json(metric) for metric in result.metrics],
        "winner": {
            "label": result.winner,
            "best": result.best,
            "not_behind": list(result.not_behind),
        },
    }


def _number(value: float | None) -> str:
    return "-" if value is None else f"{value:.4f}"


def _p(value: float | None) -> str:
    return "-" if value is None else f"{value:.4f}" if value >= 0.0001 else f"{value:.1e}"


def _print_table(result: VariantComparison) -> None:
    _out.print(f"suite   {result.suite}")
    if result.dataset_changed:
        _out.print("note    the dataset differs between variants; only shared cases are paired")
    width = max(len(variant.label) for variant in result.variants)
    for variant in result.variants:
        _out.print(f"variant {variant.label:<{width}}  {variant.run.run_id}")
    for metric in result.metrics:
        name = metric.name + (" *" if metric.critical else "")
        means = "  ".join(f"{label}={_number(mean)}" for label, mean in metric.means.items())
        level = f"{result.stats.confidence * 100:g}"
        _out.print("")
        _out.print(f"{name}  ({means}; Holm over {metric.family_size} pair(s) at {level}%)")
        _out.print(
            f"  {'pair':<{2 * width + 4}} {'delta':>9} {'CI (Holm step)':>23} {'p':>8} "
            f"{'p Holm':>8} {'verdict':<12} {'MDE':>7}"
        )
        for pair in metric.pairs:
            label = f"{pair.head} vs {pair.base}"
            c = pair.comparison
            if c is None:
                _out.print(f"  {label:<{2 * width + 4}} n/a  {pair.problem}")
                continue
            ci = "-" if c.ci is None else f"[{c.ci.low:+.4f}, {c.ci.high:+.4f}]"
            delta = "-" if c.delta is None else f"{c.delta:+.4f}"
            _out.print(
                f"  {label:<{2 * width + 4}} {delta:>9} {ci:>23} {_p(pair.p_value):>8} "
                f"{_p(pair.p_holm):>8} {pair.verdict or '-':<12} {_number(c.mde):>7}"
            )
    _out.print("")
    _out.print(f"decision metric: {result.decision_metric}")
    if result.winner is not None:
        _out.print(f"winner: {result.winner}")
    elif result.best is not None:
        _out.print(
            f"no winner: {result.best} has the best mean; not significantly behind it: "
            + ", ".join(result.not_behind)
        )
    else:
        _out.print("no winner: no variant has a mean on the decision metric")
    for metric in result.metrics:
        for pair in metric.pairs:
            lines = [*pair.notes]
            if pair.base_only or pair.head_only:
                lines.append(
                    f"{pair.base_only} case(s) only in {pair.base}, {pair.head_only} only in "
                    f"{pair.head}, left out of the pairing"
                )
            for line in lines:
                _out.print(f"{metric.name} ({pair.head} vs {pair.base}): {line}")
    if any(metric.critical for metric in result.metrics):
        _out.print("* critical metric")


def ab(
    variants: Annotated[
        list[str],
        typer.Argument(
            help="Variants: `[label=]run`, `run` being a run.json path, its directory or run_id. "
            "At least two.",
            show_default=False,
        ),
    ],
    metric: Annotated[
        str | None,
        typer.Option(
            "--metric",
            help="Decision metric. Default: the first critical metric, else the first.",
            show_default=False,
        ),
    ] = None,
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
    """Compare N variants (recorded runs) pair by pair with Holm-Bonferroni and elect a winner.

    Exits with 0 when the result is printed; 1 when a run or the config cannot be read, the
    runs are of different suites, a run or label repeats, or the decision metric does not
    exist; 2 with fewer than two variants.
    """
    if len(variants) < 2:
        _err.print("error: an A/B needs at least two variants")
        raise typer.Exit(code=2)
    stats = StatsConfig()
    if config is not None:
        try:
            stats = load_config(config, check_dataset=False).config.stats
        except DatasetError as exc:
            _err.print(f"error: {exc}")
            raise typer.Exit(code=1) from None
    try:
        loaded = []
        for argument in variants:
            label, reference = parse_variant(argument)
            run = load_run(reference)
            loaded.append(Variant(label or run.run_id, run))
        result = compare_variants(loaded, stats, metric)
    except (RunNotFoundError, VariantError) as exc:
        _err.print(f"error: {exc}")
        raise typer.Exit(code=1) from None
    if as_json:
        typer.echo(json.dumps(ab_json(result), ensure_ascii=False))
    else:
        _print_table(result)
