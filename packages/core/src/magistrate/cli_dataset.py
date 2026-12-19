"""`magistrate dataset ...`: validate, version with DVC (add, push, pull) and diff datasets."""

import json
import os
import tempfile
from pathlib import Path
from typing import Annotated

import typer
from pydantic import JsonValue
from rich.console import Console

from magistrate import dvc
from magistrate.datasets import DatasetError, Suite, load_suite
from magistrate.datasets._paths import PathRuleError, is_absolute, resolve_inside
from magistrate.datasets.config import load_config
from magistrate.datasets.diff import DatasetDiff, diff_files
from magistrate.importing import (
    RunImportError,
    append_cases,
    case_line,
    importer_registry,
    load_executions,
    to_cases,
)
from magistrate.plugins import PluginKindError
from magistrate_contracts import PluginContext, PluginParamError

EXIT_USAGE = 2

app = typer.Typer(
    name="dataset",
    help="Validate, version (DVC) and compare datasets.",
    no_args_is_help=True,
    add_completion=False,
)

# Issues contain `[case-id]`: markup off, so Rich does not read it as a style tag.
_out = Console(markup=False, highlight=False, soft_wrap=True)
_err = Console(stderr=True, markup=False, highlight=False, soft_wrap=True)


ConfigOption = Annotated[
    Path, typer.Option("--config", "-c", help="Suite config to read.", show_default=True)
]
JsonOption = Annotated[
    bool, typer.Option("--json", help="Print one JSON object on stdout, and nothing else.")
]
RemoteOption = Annotated[
    str | None,
    typer.Option("--remote", "-r", help="DVC remote to use (default: the DVC default remote)."),
]
TagOption = Annotated[
    list[str] | None,
    typer.Option("--tag", help="Keep only cases with this tag (repeatable: any of them)."),
]


ImportKind = Annotated[str, typer.Argument(help="Importer kind, e.g. builtin.jsonl.")]
ImportOut = Annotated[
    Path, typer.Option("--out", "-o", help="JSONL dataset to append the cases to.")
]
ImportParams = Annotated[
    list[str] | None,
    typer.Option("--param", help="Importer parameter as key=value (text; repeatable)."),
]
ImportTags = Annotated[
    list[str] | None, typer.Option("--tag", help="Extra tag for every imported case (repeatable).")
]
ExpectedFromOutput = Annotated[
    bool,
    typer.Option(
        "--expected-from-output",
        help="Use the recorded output as `expected` when the execution has none.",
    ),
]
DryRun = Annotated[
    bool, typer.Option("--dry-run", help="Print the cases that would be appended; write nothing.")
]


def make_dvc() -> dvc.DvcRunner:
    """The DVC runner of the commands; tests replace this function with a fake."""
    return dvc.SubprocessDvc()


def _fail_issues(exc: DatasetError) -> typer.Exit:
    noun = "problem" if len(exc.issues) == 1 else "problems"
    _err.print(f"error: {len(exc.issues)} {noun} found")
    for issue in exc.issues:
        _err.print(f"  {issue}")
    return typer.Exit(code=1)


def _fail(message: str) -> typer.Exit:
    _err.print(f"error: {message}")
    return typer.Exit(code=1)


def _summary(suite: Suite) -> dict[str, str | int]:
    dataset = suite.dataset
    unique = {ref.path: ref.files for ref in dataset.refs}
    return {
        "suite": suite.config.suite,
        "dataset_path": dataset.path.relative_to(suite.root).as_posix(),
        "cases": len(dataset.cases),
        "total_cases": dataset.total_cases,
        "refs": len(unique),
        "files": sum(unique.values()),
        "dataset_hash": dataset.hash,
    }


@app.command()
def validate(
    config: ConfigOption = Path("magistrate.yaml"),
    as_json: JsonOption = False,
    tag: TagOption = None,
) -> None:
    """Load the suite config and its dataset, then print the case count and the dataset hash.

    With --tag and `dataset.sample`, `cases` counts the selected cases and `total_cases` the
    whole dataset. Exits with 1 when the config or the dataset has problems (or no case has the
    tags), listing all of them on stderr.
    """
    try:
        suite = load_suite(config, tags=tuple(tag or ()))
    except DatasetError as exc:
        raise _fail_issues(exc) from None

    summary = _summary(suite)
    if as_json:
        typer.echo(json.dumps(summary, ensure_ascii=False))
        return
    _out.print(f"suite         {summary['suite']}")
    _out.print(f"dataset       {summary['dataset_path']}")
    _out.print(f"cases         {summary['cases']}")
    _out.print(f"total_cases   {summary['total_cases']}")
    _out.print(f"refs          {summary['refs']} ({summary['files']} files)")
    _out.print(f"dataset_hash  {summary['dataset_hash']}")


def _lexical_inside(root: Path, raw: str) -> str:
    """A path that stays inside `root`, without requiring it to exist (it may come with a pull)."""
    if not raw or is_absolute(raw) or not Path(os.path.normpath(root / raw)).is_relative_to(root):
        msg = f"{raw!r} is outside the config directory ({root})"
        raise PathRuleError(msg)
    return Path(os.path.normpath(raw)).as_posix()


def _is_tracked(root: Path, dataset_path: Path) -> bool:
    """A `.dvc` file for the dataset or for a parent directory, up to the repo (or config) root."""
    top = dvc.find_repo_root(root) or root
    for candidate in (dataset_path, *dataset_path.parents):
        if candidate == top:
            break
        if candidate.with_name(candidate.name + ".dvc").is_file():
            return True
    return False


def _transfer_path(root: Path, raw: str) -> str:
    """Like `_lexical_inside`, and also rejects a symlink that escapes when the path exists."""
    relative = _lexical_inside(root, raw)
    if (root / relative).exists():
        return resolve_inside(root, relative)[1]
    return relative


def _dataset_files(config: Path) -> tuple[Path, Path, str]:
    """`(root, dataset path, dataset path relative to root)` without needing the file."""
    try:
        loaded = load_config(config, check_dataset=False)
    except DatasetError as exc:
        raise _fail_issues(exc) from None
    try:
        relative = loaded.dataset_path.relative_to(loaded.root).as_posix()
    except ValueError:
        raise _fail(
            f"dataset.path {loaded.config.dataset.path!r} is outside the config directory "
            f"({loaded.root})"
        ) from None
    return loaded.root, loaded.dataset_path, relative


def _report(suite: Suite, as_json: bool, extra: dict[str, object] | None = None) -> None:
    summary: dict[str, object] = {
        "dataset_path": suite.dataset.path.relative_to(suite.root).as_posix(),
        "cases": len(suite.dataset.cases),
        "dataset_hash": suite.dataset.hash,
        **(extra or {}),
    }
    if as_json:
        typer.echo(json.dumps(summary, ensure_ascii=False))
        return
    for key, value in summary.items():
        shown = ", ".join(value) if isinstance(value, list) else value
        _out.print(f"{key:<13} {shown}")


@app.command()
def add(
    paths: Annotated[
        list[str] | None,
        typer.Argument(help="Extra paths to version with the dataset, e.g. fixtures."),
    ] = None,
    config: ConfigOption = Path("magistrate.yaml"),
    as_json: JsonOption = False,
) -> None:
    """Validate the suite, then version its dataset (and PATHS) with `dvc add`.

    Commit the `.dvc` files listed in the output. Exits with 1 when the suite is invalid or
    DVC is missing or fails (the DVC output goes to stderr).
    """
    try:
        suite = load_suite(config)
    except DatasetError as exc:
        raise _fail_issues(exc) from None
    extras: list[str] = []
    for raw in paths or []:
        try:
            extras.append(resolve_inside(suite.root, raw)[1])
        except PathRuleError as exc:
            raise _fail(str(exc)) from None
    dataset_rel = suite.dataset.path.relative_to(suite.root).as_posix()
    targets = list(dict.fromkeys([dataset_rel, *extras]))
    try:
        dvc.add(make_dvc(), suite.root, targets)
    except (dvc.DvcNotInstalled, dvc.DvcFailed) as exc:
        raise _fail(str(exc)) from None
    _report(suite, as_json, {"dvc_files": [f"{target}.dvc" for target in targets]})


def _transfer(
    verb: str,
    paths: list[str] | None,
    config: Path,
    remote: str | None,
    as_json: bool,
) -> None:
    root, dataset_path, dataset_rel = _dataset_files(config)
    if not _is_tracked(root, dataset_path):
        raise _fail(
            f"{dataset_rel} is not versioned with DVC ({dataset_rel}.dvc not found, "
            "nor a .dvc file for a parent directory); run `magistrate dataset add` first"
        )
    try:
        extras = [_transfer_path(root, raw) for raw in paths or []]
    except PathRuleError as exc:
        raise _fail(str(exc)) from None
    runner = make_dvc()
    action = dvc.push if verb == "push" else dvc.pull
    try:
        action(runner, root, [dataset_rel, *extras], remote)
    except (dvc.DvcNotInstalled, dvc.DvcFailed) as exc:
        raise _fail(str(exc)) from None
    try:
        suite = load_suite(config)
    except DatasetError as exc:
        raise _fail_issues(exc) from None
    _report(suite, as_json)


@app.command()
def push(
    paths: Annotated[
        list[str] | None, typer.Argument(help="Extra paths to push with the dataset.")
    ] = None,
    config: ConfigOption = Path("magistrate.yaml"),
    remote: RemoteOption = None,
    as_json: JsonOption = False,
) -> None:
    """Send the dataset (and PATHS) to the DVC remote with `dvc push`.

    The dataset must be versioned (`magistrate dataset add`). Exits with 1 when it is not, or
    DVC is missing or fails.
    """
    _transfer("push", paths, config, remote, as_json)


@app.command()
def pull(
    paths: Annotated[
        list[str] | None, typer.Argument(help="Extra paths to pull with the dataset.")
    ] = None,
    config: ConfigOption = Path("magistrate.yaml"),
    remote: RemoteOption = None,
    as_json: JsonOption = False,
) -> None:
    """Fetch the dataset (and PATHS) from the DVC remote, validate it and print its hash.

    Exits with 1 when the dataset is not versioned, DVC is missing or fails, or the dataset
    that came is invalid.
    """
    _transfer("pull", paths, config, remote, as_json)


def _diff_json(diff: DatasetDiff) -> dict[str, object]:
    return {
        "added": list(diff.added),
        "removed": list(diff.removed),
        "changed": [{"id": item.id, "fields": list(item.fields)} for item in diff.changed],
        "unchanged": diff.unchanged,
    }


def _print_diff(diff: DatasetDiff) -> None:
    _out.print(f"added      {len(diff.added)}")
    for case_id in diff.added:
        _out.print(f"  + {case_id}")
    _out.print(f"removed    {len(diff.removed)}")
    for case_id in diff.removed:
        _out.print(f"  - {case_id}")
    _out.print(f"changed    {len(diff.changed)}")
    for item in diff.changed:
        _out.print(f"  ~ {item.id}: {', '.join(item.fields)}")
    _out.print(f"unchanged  {diff.unchanged}")


@app.command()
def diff(
    old: Annotated[Path | None, typer.Argument(help="Older dataset file.")] = None,
    new: Annotated[Path | None, typer.Argument(help="Newer dataset file.")] = None,
    rev: Annotated[
        str | None,
        typer.Option(
            "--rev", help="Compare the suite dataset at this git revision with the workspace."
        ),
    ] = None,
    config: ConfigOption = Path("magistrate.yaml"),
    as_json: JsonOption = False,
) -> None:
    """Compare two datasets case by case: OLD NEW (no DVC), or --rev REV against the workspace.

    Lists added, removed and changed cases (with the changed fields). Exits with 0 when the diff
    is computed, with or without differences; 1 when a side is invalid or cannot be obtained;
    2 on a usage error.
    """
    files = [path for path in (old, new) if path is not None]
    if (rev is None and len(files) != 2) or (rev is not None and files):
        _err.print("error: pass either OLD and NEW (two dataset files) or --rev REV, not both")
        raise typer.Exit(code=2)
    try:
        if rev is not None:
            result = _diff_revision(config, rev)
        else:
            result = diff_files(files[0].absolute(), files[1].absolute())
    except DatasetError as exc:
        raise _fail_issues(exc) from None
    except (dvc.DvcNotInstalled, dvc.DvcFailed) as exc:
        raise _fail(str(exc)) from None
    if as_json:
        typer.echo(json.dumps(_diff_json(result), ensure_ascii=False))
        return
    _print_diff(result)


def _diff_revision(config: Path, rev: str) -> DatasetDiff:
    loaded = load_config(config)
    repo = dvc.find_repo_root(loaded.root)
    if repo is None:
        raise _fail(f"{loaded.root} is not inside a git repository (no .git found)")
    relative = loaded.dataset_path.relative_to(repo).as_posix()
    with tempfile.TemporaryDirectory(prefix="magistrate-diff-") as tmp:
        old_path = Path(tmp) / loaded.dataset_path.name
        dvc.get_revision(make_dvc(), repo, relative, rev, old_path)
        return diff_files(old_path, loaded.dataset_path)


def _parse_params(raw: list[str]) -> dict[str, JsonValue]:
    params: dict[str, JsonValue] = {}
    for item in raw:
        key, separator, value = item.partition("=")
        if not separator or not key:
            _err.print(f"error: --param must be key=value, got {item!r}")
            raise typer.Exit(code=EXIT_USAGE)
        if key in params:
            _err.print(f"error: --param {key!r} given more than once")
            raise typer.Exit(code=EXIT_USAGE)
        params[key] = value
    return params


@app.command("import")
def import_executions(
    kind: ImportKind,
    out: ImportOut,
    param: ImportParams = None,
    tag: ImportTags = None,
    expected_from_output: ExpectedFromOutput = False,
    dry_run: DryRun = False,
) -> None:
    """Import recorded executions as regression cases (DS-07).

    The importer `kind` (an entry point of the `magistrate.importers` group, or builtin.jsonl)
    lists the executions; each becomes a case tagged `imported`, with its origin in
    `metadata.imported_from`. Cases whose id is already in --out are skipped, so importing the
    same thing again changes nothing. With --dry-run, prints the new cases as JSON lines and
    writes nothing. Exits with 1 when the importer or the destination cannot be used.
    """
    params = _parse_params(param or [])
    registry = importer_registry()
    try:
        plugin = registry.get(kind)
    except PluginKindError as exc:
        raise _fail(str(exc)) from None
    try:
        importer = plugin.build(params, PluginContext(root=Path.cwd(), environ=dict(os.environ)))
    except PluginParamError as exc:
        where = f" {exc.param!r}" if exc.param else ""
        raise _fail(f"importer {kind!r}: parameter{where}: {exc.message}") from None
    except Exception as exc:
        raise _fail(f"importer {kind!r} failed to build: {type(exc).__name__}: {exc}") from None
    try:
        cases = to_cases(
            load_executions(importer, kind),
            tags=tuple(tag or ()),
            expected_from_output=expected_from_output,
        )
        result = append_cases(cases, out, dry_run=dry_run)
    except RunImportError as exc:
        raise _fail(str(exc)) from None
    if dry_run:
        for case in result.added:
            typer.echo(case_line(case))
        return
    _out.print(
        f"imported {len(result.added)} cases, skipped {len(result.skipped)} already in "
        f"{out.as_posix()}"
    )
