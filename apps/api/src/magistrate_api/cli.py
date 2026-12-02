"""`magistrate-api`: migrate, sync, rebuild and serve (spec run-store, spec http-api)."""

from collections.abc import Callable
from pathlib import Path
from typing import Annotated

import typer
import uvicorn
from rich.console import Console
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError

from magistrate.datasets import DatasetError
from magistrate.datasets.config import load_config
from magistrate.runs import DEFAULT_RUNS_DIR
from magistrate_api.api import DEFAULT_CORS_ORIGINS, Settings, create_app
from magistrate_api.db import make_engine, mask_url, normalize_url
from magistrate_api.migrations import upgrade
from magistrate_api.projection import (
    ArtifactsDirError,
    SchemaMissingError,
    SyncReport,
    rebuild,
    sync,
)
from magistrate_contracts import StatsConfig

__all__ = ["app"]

app = typer.Typer(
    add_completion=False,
    no_args_is_help=True,
    help="Postgres projection of Magistrate runs and the HTTP API that serves them.",
)

_out = Console(markup=False, highlight=False, soft_wrap=True)
_err = Console(stderr=True, markup=False, highlight=False, soft_wrap=True)

DatabaseUrl = Annotated[
    str | None,
    typer.Option(
        "--database-url",
        envvar="MAGISTRATE_DATABASE_URL",
        help="Database URL (postgresql://user:password@host/db). Never printed with the password.",
        show_default=False,
    ),
]
ArtifactsDir = Annotated[
    Path,
    typer.Option(
        "--artifacts",
        envvar="MAGISTRATE_ARTIFACTS_DIR",
        help="Directory of the run artifacts (<run_id>/run.json).",
    ),
]


def _require_url(url: str | None) -> str:
    if not url:
        _err.print(
            "error: no database configured: pass --database-url or set MAGISTRATE_DATABASE_URL"
        )
        raise typer.Exit(code=2)
    return url


def _redact(message: str, url: str) -> str:
    """`message` without the password of `url`, in case a driver echoed it."""
    try:
        password = make_url(normalize_url(url)).password
    except Exception:
        password = None
    return message.replace(password, "***") if password else message


def _database_call[T](url: str, action: Callable[[], T]) -> T:
    try:
        return action()
    except (ArtifactsDirError, SchemaMissingError) as exc:
        _err.print(f"error: {exc}")
        raise typer.Exit(code=1) from None
    except SQLAlchemyError as exc:
        reason = _redact(str(exc).splitlines()[0] if str(exc) else type(exc).__name__, url)
        _err.print(f"error: cannot use the database {mask_url(url)}: {reason}")
        raise typer.Exit(code=1) from None


def _print_report(verb: str, report: SyncReport) -> None:
    _out.print(
        f"{verb}: {report.projected} projected, {report.present} already present, "
        f"{len(report.invalid)} invalid, {len(report.conflicts)} conflict(s)"
    )
    for line in (*report.invalid, *report.conflicts):
        _err.print(f"error: {line}")
    if report.failed:
        raise typer.Exit(code=1)


@app.command()
def migrate(database_url: DatabaseUrl = None) -> None:
    """Apply the schema migrations up to the latest one."""
    url = _require_url(database_url)
    _database_call(url, lambda: upgrade(url))
    _out.print(f"migrated {mask_url(url)} to the latest schema")


@app.command("sync")
def sync_command(
    database_url: DatabaseUrl = None, artifacts: ArtifactsDir = DEFAULT_RUNS_DIR
) -> None:
    """Project the runs of the artifacts directory that are not in the database yet."""
    url = _require_url(database_url)
    report = _database_call(url, lambda: sync(make_engine(url), artifacts))
    _print_report("sync", report)


@app.command("rebuild")
def rebuild_command(
    database_url: DatabaseUrl = None, artifacts: ArtifactsDir = DEFAULT_RUNS_DIR
) -> None:
    """Delete the projection (and the comparison cache) and rebuild it from the artifacts."""
    url = _require_url(database_url)
    report = _database_call(url, lambda: rebuild(make_engine(url), artifacts))
    _print_report("rebuild", report)


@app.command()
def serve(
    database_url: DatabaseUrl = None,
    artifacts: ArtifactsDir = DEFAULT_RUNS_DIR,
    config: Annotated[
        Path | None,
        typer.Option(
            "--config",
            "-c",
            help="Suite config whose `stats` section /compare uses. Default: the defaults.",
            show_default=False,
        ),
    ] = None,
    host: Annotated[
        str, typer.Option(help="Address to listen on; the API has no authentication.")
    ] = "127.0.0.1",
    port: Annotated[int, typer.Option(min=1, max=65535, help="Port to listen on.")] = 8000,
    cors_origin: Annotated[
        list[str] | None,
        typer.Option(
            "--cors-origin",
            help="Browser origin allowed to read the API (repeatable). "
            "Default: the local dashboard, http://localhost:3100 and http://127.0.0.1:3100.",
            show_default=False,
        ),
    ] = None,
    no_cors: Annotated[
        bool,
        typer.Option("--no-cors", help="Allow no browser origin (ignores --cors-origin)."),
    ] = False,
) -> None:
    """Serve the HTTP API."""
    url = _require_url(database_url)
    stats = StatsConfig()
    if config is not None:
        try:
            stats = load_config(config, check_dataset=False).config.stats
        except DatasetError as exc:
            _err.print(f"error: {exc}")
            raise typer.Exit(code=1) from None
    origins = () if no_cors else tuple(cors_origin) if cors_origin else DEFAULT_CORS_ORIGINS
    api = create_app(
        Settings(database_url=url, artifacts_dir=artifacts, stats=stats, cors_origins=origins)
    )
    _out.print(f"serving on http://{host}:{port} (database {mask_url(url)})")
    uvicorn.run(api, host=host, port=port)
