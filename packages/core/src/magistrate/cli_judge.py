"""`magistrate judge`: compare two runs with a pairwise judge, and calibrate a judge (ADR-0016).

Both commands reuse a `builtin.judge` metric of the config (`--metric`): the rubric, the
provider, the model, the mode and the recordings come from it.
"""

import asyncio
from collections.abc import Coroutine
from pathlib import Path
from typing import Annotated, Any

import typer

from magistrate.cli_run import (
    EXIT_INTERRUPTED,
    EXIT_USAGE,
    JudgeModeOption,
    _err,
    _fail,
    _out,
)
from magistrate.datasets import DatasetError, Suite, load_suite
from magistrate.judge.calibration import (
    DEFAULT_MIN_KAPPA,
    CalibrationError,
    CalibrationResult,
    load_calibration_set,
    run_calibration,
)
from magistrate.judge.metric import JudgeScorer
from magistrate.judge.pairwise import PairwiseError, PairwiseResult, compare_runs
from magistrate.judge.select import NotAJudgeMetricError, select_judge
from magistrate.metrics.resolve import MetricConfigError
from magistrate.runs import RunNotFoundError, load_run

__all__ = ["app"]

app = typer.Typer(
    name="judge",
    help="Compare runs with a pairwise LLM judge and calibrate a judge against human labels.",
    no_args_is_help=True,
    add_completion=False,
)

_ConfigOption = Annotated[
    Path, typer.Option("--config", "-c", help="Suite config to read.", show_default=True)
]
_MetricOption = Annotated[
    str, typer.Option("--metric", help="Name of a builtin.judge metric of the config.")
]
_ModeOption = Annotated[
    JudgeModeOption | None,
    typer.Option(
        "--judge-mode",
        help="Override the mode of every builtin.judge metric.",
        case_sensitive=False,
        show_default=False,
    ),
]
_JsonOption = Annotated[
    bool, typer.Option("--json", help="Print one JSON object on stdout, and nothing else.")
]


def _load_suite(config: Path) -> Suite:
    try:
        return load_suite(config)
    except DatasetError as exc:
        noun = "problem" if len(exc.issues) == 1 else "problems"
        raise _fail(f"{len(exc.issues)} {noun} found", tuple(map(str, exc.issues))) from None


def _select(suite: Suite, metric: str, mode: JudgeModeOption | None) -> JudgeScorer:
    try:
        return select_judge(suite, metric, judge_mode=mode.value if mode is not None else None)
    except NotAJudgeMetricError as exc:
        _err.print(f"error: {exc}")
        raise typer.Exit(code=EXIT_USAGE) from None
    except MetricConfigError as exc:
        noun = "problem" if len(exc.issues) == 1 else "problems"
        raise _fail(f"{len(exc.issues)} metric {noun} found", tuple(map(str, exc.issues))) from None


def _number(value: float | None, spec: str = ".4f") -> str:
    return "-" if value is None else format(value, spec)


# ------------------------------------------------------------------ pairwise


def _print_pairwise(result: PairwiseResult) -> None:
    _out.print(f"base          {result.base_run_id}")
    _out.print(f"head          {result.head_run_id}")
    _out.print(f"judge         {result.provider} {result.model} ({result.mode})")
    _out.print(
        f"pairs         {result.judged} judged, {result.skipped} skipped, {result.errors} errors"
    )
    _out.print(f"head wins     {result.wins}")
    _out.print(f"ties          {result.ties}")
    _out.print(f"head losses   {result.losses}")
    _out.print(f"consistency   {_number(result.consistency, '.2%')}")
    if result.interval is None:
        interval = ""
    else:
        low, high = result.interval
        interval = f"  [{result.confidence:.0%} CI {low:+.4f}, {high:+.4f}]"
    _out.print(f"preference    {_number(result.mean_preference, '+.4f')}{interval}")
    _out.print(f"verdict       {result.verdict}")


async def _closing[T](scorer: JudgeScorer, work: Coroutine[Any, Any, T]) -> T:
    """Run `work`, then close the scorer in the same event loop.

    The live provider's HTTP client is bound to the loop that opened it: closing it from a
    second `asyncio.run` raises "Event loop is closed" after the judge was already paid.
    """
    try:
        return await work
    finally:
        await scorer.aclose()


@app.command()
def pairwise(
    base: Annotated[str, typer.Argument(help="Base run: a run.json, its directory or a run_id.")],
    head: Annotated[str, typer.Argument(help="Head run: a run.json, its directory or a run_id.")],
    metric: _MetricOption,
    config: _ConfigOption = Path("magistrate.yaml"),
    judge_mode: _ModeOption = None,
    as_json: _JsonOption = False,
    out: Annotated[
        Path | None,
        typer.Option(
            "--out",
            "-o",
            help="Write the full result (JSON) to this file; it must not exist.",
            show_default=False,
        ),
    ] = None,
) -> None:
    """Ask a judge which of two runs answers better, case by case, with positions swapped.

    Every pair is judged twice (base first, then head first); contradictory answers make the
    pair a tie. Exits with 0 when the comparison finishes, whatever the verdict; 1 when a run,
    the config, the dataset or the metric cannot be used, the runs are not comparable, or --out
    exists; 2 on a usage error (--metric is not a builtin.judge metric of the config).
    """
    if out is not None and out.exists():
        raise _fail(f"{out} already exists; it is never overwritten", ())
    suite = _load_suite(config)
    scorer = _select(suite, metric, judge_mode)
    try:
        base_run, head_run = load_run(base), load_run(head)
    except RunNotFoundError as exc:
        asyncio.run(scorer.aclose())
        raise _fail(str(exc), ()) from None
    try:
        result = asyncio.run(
            _closing(scorer, compare_runs(base_run, head_run, suite, scorer, metric=metric))
        )
    except PairwiseError as exc:
        raise _fail(str(exc), ()) from None
    except KeyboardInterrupt:
        _err.print("interrupted")
        raise typer.Exit(code=EXIT_INTERRUPTED) from None
    if result.errors:
        failed = next(pair for pair in result.pairs if pair.error)
        noun = "pair" if result.errors == 1 else "pairs"
        _err.print(
            f"warning: {result.errors} {noun} failed to be judged; "
            f"first: {failed.case_id}: {failed.error}"
        )
    document = result.model_dump_json(indent=2)
    if out is not None:
        try:
            out.parent.mkdir(parents=True, exist_ok=True)
            with out.open("x", encoding="utf-8") as handle:
                handle.write(document + "\n")
        except FileExistsError:
            raise _fail(f"{out} already exists; it is never overwritten", ()) from None
    if as_json:
        typer.echo(result.model_dump_json())
        return
    _print_pairwise(result)


# ------------------------------------------------------------------ calibrate


def _print_calibration(result: CalibrationResult, labels: Path) -> None:
    _out.print(f"labels          {labels}")
    _out.print(f"judge           {result.provider} {result.model} ({result.mode})")
    _out.print(f"items           {result.items} ({result.scored} scored)")
    _out.print(f"weighted kappa  {_number(result.weighted_kappa)}")
    _out.print(f"kappa           {_number(result.kappa)}")
    _out.print(f"spearman        {_number(result.spearman)}")
    _out.print(f"exact agreement {_number(result.exact_agreement, '.2%')}")
    _out.print("")
    scores = range(result.scale_min, result.scale_max + 1)
    _out.print("confusion (rows: human label, columns: judge score)")
    _out.print("      " + " ".join(f"{score:>4}" for score in scores))
    for score, row in zip(scores, result.confusion, strict=True):
        _out.print(f"{score:>5} " + " ".join(f"{count:>4}" for count in row))
    _out.print("")
    _out.print(f"threshold       {result.threshold}")
    _out.print(f"passed          {'yes' if result.passed else 'no'}")


@app.command()
def calibrate(
    metric: _MetricOption,
    labels: Annotated[
        Path,
        typer.Option("--labels", help="CalibrationSet file (YAML or JSON) with human labels."),
    ],
    config: _ConfigOption = Path("magistrate.yaml"),
    judge_mode: _ModeOption = None,
    min_kappa: Annotated[
        float,
        typer.Option(
            "--min-kappa",
            min=0,
            max=1,
            help="Minimum weighted kappa to pass (PRD section 11: 0.6).",
            show_default=True,
        ),
    ] = DEFAULT_MIN_KAPPA,
    as_json: _JsonOption = False,
) -> None:
    """Measure how much a judge agrees with human labels (weighted kappa, kappa, Spearman).

    Exits with 0 when the weighted kappa reaches --min-kappa and every item was scored; 1 when
    it does not, or when the config, the metric, the labels file or a label is invalid; 2 on a
    usage error (--metric is not a builtin.judge metric of the config, --min-kappa out of 0..1).
    """
    suite = _load_suite(config)
    scorer = _select(suite, metric, judge_mode)
    try:
        labelled = load_calibration_set(labels, scorer)
    except CalibrationError as exc:
        asyncio.run(scorer.aclose())
        raise _fail(str(exc), ()) from None
    try:
        result = asyncio.run(
            _closing(
                scorer,
                run_calibration(labelled, suite, scorer, metric=metric, min_kappa=min_kappa),
            )
        )
    except KeyboardInterrupt:
        _err.print("interrupted")
        raise typer.Exit(code=EXIT_INTERRUPTED) from None
    unscored = [item for item in result.results if item.score is None]
    for item in unscored:
        _err.print(f"warning: item {item.id}: not scored: {item.error}")
    if as_json:
        typer.echo(result.model_dump_json())
    else:
        _print_calibration(result, labels)
    if not result.passed:
        raise typer.Exit(code=1)
