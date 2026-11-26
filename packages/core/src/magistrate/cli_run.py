"""`magistrate run`: execute a suite and write its `run.json` (RUN-01 to RUN-04, RUN-07)."""

import asyncio
import json
import os
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.progress import BarColumn, MofNCompleteColumn, Progress, TextColumn, TimeElapsedColumn

from magistrate.datasets import DatasetError, Suite, load_suite
from magistrate.runner.env import InterpolationError
from magistrate.runner.execute import PairResult, run_suite
from magistrate.runner.targets import TargetSetupError
from magistrate_contracts import RunArtifact

__all__ = ["DEFAULT_RUNS_DIR", "run"]

DEFAULT_RUNS_DIR = Path(".magistrate") / "runs"
EXIT_INTERRUPTED = 130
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


def _write_new(path: Path, artifact: RunArtifact) -> None:
    """Write `path` atomically, never replacing an existing file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(artifact.model_dump_json(indent=2) + "\n", encoding="utf-8")
    try:
        os.link(temporary, path)  # fails if `path` exists: no clobbering, even in a race
    finally:
        temporary.unlink()


def _summary(artifact: RunArtifact, path: Path) -> dict[str, object]:
    return {
        "run_id": artifact.run_id,
        "run_path": os.fspath(path),
        "results": len(artifact.cases),
        "infra_errors": sum(1 for case in artifact.cases if case.infra_error is not None),
        "agent_errors": sum(
            1 for case in artifact.cases if case.outcome is not None and case.outcome.error
        ),
        "cost_usd": round(artifact.totals.cost_usd, 6),
        "duration_s": round(artifact.totals.duration_s, 3),
    }


def _execute(suite: Suite) -> RunArtifact:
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
            )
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
) -> None:
    """Run every case of the suite against its target and write run.json.

    Exits with 0 when run.json is written, even if some cases failed; 1 when the config, the
    dataset or the target cannot be used, or --out exists; 130 when interrupted.
    """
    if out is not None and out.exists():
        raise _fail(f"{out} already exists; run.json is never overwritten", ())
    try:
        suite = load_suite(config)
    except DatasetError as exc:
        noun = "problem" if len(exc.issues) == 1 else "problems"
        raise _fail(f"{len(exc.issues)} {noun} found", tuple(map(str, exc.issues))) from None
    if suite.config.run.max_cost_usd is not None:
        _err.print("warning: run.max_cost_usd is not enforced yet; the run is not capped")

    try:
        artifact = _execute(suite)
    except InterpolationError as exc:
        raise _fail("cannot resolve the target config", exc.problems) from None
    except TargetSetupError as exc:
        raise _fail("cannot prepare the target", exc.problems) from None
    except KeyboardInterrupt:
        _err.print("interrupted: target processes stopped, no run.json written")
        raise typer.Exit(code=EXIT_INTERRUPTED) from None

    path = out if out is not None else DEFAULT_RUNS_DIR / artifact.run_id / "run.json"
    try:
        _write_new(path, artifact)
    except FileExistsError:
        raise _fail(f"{path} already exists; run.json is never overwritten", ()) from None

    summary = _summary(artifact, path)
    if as_json:
        typer.echo(json.dumps(summary, ensure_ascii=False))
        return
    _out.print(f"run_id        {summary['run_id']}")
    _out.print(f"run.json      {summary['run_path']}")
    _out.print(f"results       {summary['results']}")
    _out.print(f"infra errors  {summary['infra_errors']}")
    _out.print(f"agent errors  {summary['agent_errors']}")
    _out.print(f"cost (USD)    {summary['cost_usd']:.4f} (reported by the target)")
    _out.print(f"duration      {summary['duration_s']:.1f} s")
