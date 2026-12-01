"""`magistrate run`: execute a suite, score it and write its `run.json` (RUN-01..07, MET-01..04)."""

import asyncio
import json
import os
from enum import StrEnum
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.progress import BarColumn, MofNCompleteColumn, Progress, TextColumn, TimeElapsedColumn

from magistrate.datasets import DatasetError, Suite, load_suite
from magistrate.metrics.resolve import MetricConfigError
from magistrate.runner.baseline import Baseline, BaselineError
from magistrate.runner.env import InterpolationError
from magistrate.runner.execute import PairResult, effective_mode, run_suite
from magistrate.runner.targets import TargetSetupError
from magistrate.runs import DEFAULT_RUNS_DIR, RunNotFoundError, load_run, write_run
from magistrate_contracts import ExecutionMode, GitInfo, JudgeMode, RunArtifact

__all__ = ["DEFAULT_RUNS_DIR", "run"]


class JudgeModeOption(StrEnum):
    live = "live"
    replay = "replay"
    fake = "fake"


class ModeOption(StrEnum):
    live = "live"
    replay = "replay"
    hybrid = "hybrid"
    fake = "fake"


EXIT_INTERRUPTED = 130
EXIT_USAGE = 2
_DIAGNOSTIC_LINES = 20

# Details and diagnostics come from the target: markup off, so Rich prints them verbatim.
_out = Console(markup=False, highlight=False, soft_wrap=True)
_err = Console(stderr=True, markup=False, highlight=False, soft_wrap=True)


def _fail(header: str, problems: tuple[str, ...]) -> typer.Exit:
    _err.print(f"error: {header}")
    for problem in problems:
        _err.print(f"  {problem}")
    return typer.Exit(code=1)


def _report_failure(pair: PairResult, max_attempts: int) -> None:
    detail = getattr(pair.result, "detail", "")
    _err.print(
        f"warning: [{pair.case_id}] repetition {pair.repetition}, "
        f"attempt {pair.attempts}/{max_attempts}: {pair.kind}: {detail}"
    )
    lines = pair.diagnostics.rstrip().splitlines()[-_DIAGNOSTIC_LINES:]
    for line in lines:
        _err.print(f"  | {line}")


MetricSummary = dict[str, dict[str, float | int | str | None]]


def _metric_summary(artifact: RunArtifact) -> MetricSummary:
    summary: MetricSummary = {}
    for name, aggregate in artifact.aggregates.items():
        errors = sum(1 for case in artifact.cases if name in case.score_errors)
        mean = round(aggregate.mean, 6) if aggregate.mean is not None else None
        summary[name] = {"mean": mean, "n": aggregate.n, "score_errors": errors}
        definition = artifact.metrics.get(name)
        if definition is not None and definition.judge is not None:
            summary[name]["judge_mode"] = definition.judge.mode
    return summary


def _warn_score_errors(artifact: RunArtifact) -> None:
    for name in artifact.metrics:
        failed = [case for case in artifact.cases if name in case.score_errors]
        if failed:
            noun = "pair" if len(failed) == 1 else "pairs"
            _err.print(
                f"warning: metric {name}: {len(failed)} {noun} failed to score; "
                f"first: {failed[0].score_errors[name]}"
            )


def _print_metrics(metrics: MetricSummary) -> None:
    if not metrics:
        return
    width = max(len("metric"), *(len(name) for name in metrics))
    judged = any("judge_mode" in values for values in metrics.values())
    judge_header = f"  {'judge':>6}" if judged else ""
    _out.print("")
    _out.print(f"{'metric':<{width}}  {'mean':>10}  {'n':>5}  {'score errors':>12}{judge_header}")
    for name, values in metrics.items():
        mean = values["mean"]
        shown = f"{mean:.4f}" if isinstance(mean, int | float) else "-"
        judge = f"  {values.get('judge_mode') or '-':>6}" if judged else ""
        _out.print(
            f"{name:<{width}}  {shown:>10}  {values['n']:>5}  {values['score_errors']:>12}{judge}"
        )


def _baseline_traces(artifact: RunArtifact) -> int:
    return sum(1 for case in artifact.cases if case.baseline_trace_ref is not None)


def _summary(artifact: RunArtifact, path: Path) -> dict[str, object]:
    summary: dict[str, object] = {
        "run_id": artifact.run_id,
        "run_path": os.fspath(path),
        "mode": artifact.mode,
        "results": len(artifact.cases),
        "infra_errors": sum(1 for case in artifact.cases if case.infra_error is not None),
        "agent_errors": sum(
            1 for case in artifact.cases if case.outcome is not None and case.outcome.error
        ),
        "cost_usd": round(artifact.totals.cost_usd, 6),
        "duration_s": round(artifact.totals.duration_s, 3),
        "metrics": _metric_summary(artifact),
    }
    if artifact.baseline_run_id is not None:
        summary["baseline_run_id"] = artifact.baseline_run_id
        summary["baseline_traces"] = _baseline_traces(artifact)
    return summary


def _execute(
    suite: Suite,
    judge_mode: JudgeMode | None,
    mode: ExecutionMode | None,
    baseline: Baseline | None = None,
) -> RunArtifact:
    pairs = len(suite.dataset.cases) * suite.config.run.repetitions
    max_attempts = suite.config.run.retries + 1
    progress = Progress(
        TextColumn("running"),
        BarColumn(),
        MofNCompleteColumn(),
        TimeElapsedColumn(),
        console=_err,
        transient=True,
        disable=not _err.is_terminal,
    )
    task = progress.add_task("cases", total=pairs)
    with progress:
        return asyncio.run(
            run_suite(
                suite,
                on_result=lambda _: progress.advance(task),
                on_failure=lambda pair: _report_failure(pair, max_attempts),
                judge_mode=judge_mode,
                mode=mode,
                baseline=baseline,
            )
        )


def _git_info(commit: str | None, branch: str | None, pr: int | None) -> GitInfo | None:
    """`GitInfo` from the options; an empty string counts as not given (CI passes empty refs)."""
    commit, branch = commit or None, branch or None
    if commit is None and branch is None and pr is None:
        return None
    return GitInfo(commit=commit, branch=branch, pr=pr)


def _load_baseline(
    reference: str | None, suite: Suite, requested: ExecutionMode | None
) -> Baseline | None:
    if reference is None:
        return None
    try:
        baseline = Baseline.from_run(load_run(reference))
        if effective_mode(suite.config, requested, has_baseline=True) is ExecutionMode.HYBRID:
            baseline.check_suite(suite.config.suite)  # an ignored baseline is never checked
    except (RunNotFoundError, BaselineError) as exc:
        raise _fail(f"cannot use the baseline: {exc}", ()) from None
    return baseline


def _warn_mode(suite: Suite, requested: ExecutionMode | None, *, has_baseline: bool) -> None:
    config = suite.config
    effective = effective_mode(config, requested, has_baseline=has_baseline)
    if requested is ExecutionMode.HYBRID and not has_baseline:
        _err.print("warning: mode hybrid needs --baseline (nothing to reuse); the run goes live")
    elif requested is None and not has_baseline and config.target.mode is ExecutionMode.HYBRID:
        _err.print(
            "warning: target.mode is hybrid, but hybrid needs --baseline (nothing to reuse); "
            "the run goes live"
        )
    elif requested is None and has_baseline and effective is not ExecutionMode.HYBRID:
        _err.print(
            "warning: the target does not declare mode hybrid in target.modes; the baseline is "
            f"ignored and the run stays in mode {effective.value}"
        )
    elif requested is not None and effective is not requested:
        _err.print(
            f"warning: the target does not declare mode {requested.value} in target.modes; "
            "the run goes live"
        )


def run(
    config: Annotated[
        Path,
        typer.Option("--config", "-c", help="Suite config to read.", show_default=True),
    ] = Path("magistrate.yaml"),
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
    judge_mode: Annotated[
        JudgeModeOption | None,
        typer.Option(
            "--judge-mode",
            help="Override the mode of every builtin.judge metric (the config_hash is kept).",
            case_sensitive=False,
            show_default=False,
        ),
    ] = None,
    mode: Annotated[
        ModeOption | None,
        typer.Option(
            "--mode",
            help=(
                "Execution mode asked of the target instead of target.mode; a mode the target "
                "does not declare in target.modes runs live (the config_hash is kept)."
            ),
            case_sensitive=False,
            show_default=False,
        ),
    ] = None,
    baseline: Annotated[
        str | None,
        typer.Option(
            "--baseline",
            help=(
                "Baseline run (run.json path, its directory or run_id): a hybrid run reuses its "
                "traces (RUN-11). Without --mode, asks for hybrid."
            ),
            show_default=False,
        ),
    ] = None,
    commit: Annotated[
        str | None,
        typer.Option("--commit", help="Commit the run comes from (recorded in run.json `git`)."),
    ] = None,
    branch: Annotated[
        str | None,
        typer.Option("--branch", help="Branch the run comes from (recorded in run.json `git`)."),
    ] = None,
    pr: Annotated[
        int | None,
        typer.Option("--pr", min=1, help="Pull request number (recorded in run.json `git`)."),
    ] = None,
) -> None:
    """Run every case of the suite against its target, score it and write run.json.

    Exits with 0 when run.json is written, even if some cases failed or failed to score; 1 when
    the config, the dataset, a metric, the baseline or the target cannot be used, or --out
    exists; 2 when --baseline is combined with a --mode other than hybrid; 130 when interrupted.
    """
    if baseline is not None and mode is not None and mode is not ModeOption.hybrid:
        _err.print(f"error: --baseline only applies to --mode hybrid, not {mode.value}")
        raise typer.Exit(code=EXIT_USAGE)
    if out is not None and out.exists():
        raise _fail(f"{out} already exists; run.json is never overwritten", ())
    try:
        suite = load_suite(config)
    except DatasetError as exc:
        noun = "problem" if len(exc.issues) == 1 else "problems"
        raise _fail(f"{len(exc.issues)} {noun} found", tuple(map(str, exc.issues))) from None
    if suite.config.run.max_cost_usd is not None:
        _err.print("warning: run.max_cost_usd is not enforced yet; the run is not capped")

    requested = ExecutionMode(mode.value) if mode is not None else None
    base = _load_baseline(baseline, suite, requested)
    _warn_mode(suite, requested, has_baseline=base is not None)

    try:
        artifact = _execute(
            suite, judge_mode.value if judge_mode is not None else None, requested, base
        )
    except MetricConfigError as exc:
        noun = "problem" if len(exc.issues) == 1 else "problems"
        raise _fail(f"{len(exc.issues)} metric {noun} found", tuple(map(str, exc.issues))) from None
    except BaselineError as exc:
        raise _fail(str(exc), ()) from None
    except InterpolationError as exc:
        raise _fail("cannot resolve the target config", exc.problems) from None
    except TargetSetupError as exc:
        raise _fail("cannot prepare the target", exc.problems) from None
    except KeyboardInterrupt:
        _err.print("interrupted: target processes stopped, no run.json written")
        raise typer.Exit(code=EXIT_INTERRUPTED) from None

    git = _git_info(commit, branch, pr)
    if git is not None:  # provenance only: never part of the config_hash
        artifact = artifact.model_copy(update={"git": git})

    path = out if out is not None else DEFAULT_RUNS_DIR / artifact.run_id / "run.json"
    try:
        write_run(path, artifact)
    except FileExistsError:
        raise _fail(f"{path} already exists; run.json is never overwritten", ()) from None

    _warn_score_errors(artifact)
    summary = _summary(artifact, path)
    if as_json:
        typer.echo(json.dumps(summary, ensure_ascii=False))
        return
    _out.print(f"run_id        {summary['run_id']}")
    _out.print(f"run.json      {summary['run_path']}")
    _out.print(f"mode          {summary['mode']}")
    if artifact.baseline_run_id is not None:
        _out.print(
            f"baseline      {artifact.baseline_run_id} "
            f"({_baseline_traces(artifact)} of {summary['results']} pairs with trace)"
        )
    _out.print(f"results       {summary['results']}")
    _out.print(f"infra errors  {summary['infra_errors']}")
    _out.print(f"agent errors  {summary['agent_errors']}")
    _out.print(f"cost (USD)    {summary['cost_usd']:.4f} (reported by the target)")
    _out.print(f"duration      {summary['duration_s']:.1f} s")
    _print_metrics(_metric_summary(artifact))
