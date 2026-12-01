"""`magistrate github ...`: the pull request side of the CI gate (CI-02)."""

import json
import os
from pathlib import Path
from typing import Annotated

import httpx
import typer
from rich.console import Console

from magistrate.github import (
    DEFAULT_API_URL,
    DEFAULT_AUTHOR,
    ArtifactNotFoundError,
    GitHubError,
    fetch_run,
    upsert_comment,
)
from magistrate.runs import write_run

__all__ = ["app"]

app = typer.Typer(
    name="github",
    help="Talk to GitHub from a workflow: the PR comment of the gate and the published baseline.",
    no_args_is_help=True,
    add_completion=False,
)

_out = Console(markup=False, highlight=False, soft_wrap=True)
_err = Console(stderr=True, markup=False, highlight=False, soft_wrap=True)

transport: httpx.BaseTransport | None = None
"""Replaced by the tests with a mock transport; None means the real network."""


def _fail(message: str) -> typer.Exit:
    _err.print(f"error: {message}")
    return typer.Exit(code=1)


EXIT_NO_ARTIFACT = 3


def _pr_from_event() -> int:
    path = os.environ.get("GITHUB_EVENT_PATH")
    if not path:
        raise _fail("no pull request number: pass --pr or set GITHUB_EVENT_PATH")
    try:
        event = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise _fail(f"cannot read the event in {path}: {exc}") from None
    number = (event.get("pull_request") or {}).get("number") if isinstance(event, dict) else None
    if not isinstance(number, int) or isinstance(number, bool) or number < 1:
        raise _fail(f"the event in {path} is not a pull request; pass --pr")
    return number


@app.command(name="comment")
def comment(
    body_file: Annotated[
        Path, typer.Option("--body-file", help="Markdown file with the comment body.")
    ],
    key: Annotated[
        str,
        typer.Option("--key", "-k", help="Identifies the comment: one comment per key and PR."),
    ],
    pr: Annotated[
        int | None,
        typer.Option("--pr", min=1, help="Pull request number. Default: from GITHUB_EVENT_PATH."),
    ] = None,
    author: Annotated[
        str, typer.Option("--author", help="Only a comment by this login is edited.")
    ] = DEFAULT_AUTHOR,
) -> None:
    """Create the pull request comment of KEY, or edit it in place when it exists.

    Reads GITHUB_TOKEN, GITHUB_REPOSITORY and GITHUB_API_URL. Prints the comment URL. Exits with
    0 when the comment is posted; 1 when the token, the repository, the pull request or the body
    is missing, or the API answers with an error.
    """
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        raise _fail("GITHUB_TOKEN is not set")
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    if repo.count("/") != 1 or not all(repo.split("/")):
        raise _fail("GITHUB_REPOSITORY must be owner/name")
    if not key.strip():
        raise _fail("--key must not be empty")
    number = pr if pr is not None else _pr_from_event()
    try:
        body = body_file.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise _fail(f"cannot read {body_file}: {exc}") from None
    try:
        posted = upsert_comment(
            repo=repo,
            pr=number,
            body=body,
            key=key,
            token=token,
            api_url=os.environ.get("GITHUB_API_URL") or DEFAULT_API_URL,
            author=author,
            transport=transport,
        )
    except GitHubError as exc:
        raise _fail(str(exc)) from None
    action = "created" if posted.created else "updated"
    _err.print(f"comment {action} on {repo}#{number}")
    _out.print(posted.url)


@app.command(name="fetch-run")
def fetch_run_command(
    name: Annotated[str, typer.Option("--name", help="Name of the workflow artifact.")],
    out: Annotated[Path, typer.Option("--out", "-o", help="Where to write the run.json.")],
    commit: Annotated[
        str | None,
        typer.Option("--commit", help="Require the run.json to be of this commit (git.commit)."),
    ] = None,
    branch: Annotated[
        str | None,
        typer.Option("--branch", help="Only artifacts of runs on this branch (head_branch)."),
    ] = None,
    repo: Annotated[
        str | None,
        typer.Option("--repo", help="owner/name. Default: GITHUB_REPOSITORY."),
    ] = None,
) -> None:
    """Download the baseline run.json published as a workflow artifact (CI-04).

    Reads GITHUB_TOKEN, GITHUB_REPOSITORY and GITHUB_API_URL. Exits with 0 when OUT is written;
    3 when there is no trusted unexpired artifact with that name (artifacts of fork runs, of
    another commit than --commit or of another branch than --branch are skipped);
    1 on any other error (the API, a zip without exactly one run.json, an invalid run.json,
    another commit, OUT exists).
    """
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        raise _fail("GITHUB_TOKEN is not set")
    repository = repo or os.environ.get("GITHUB_REPOSITORY", "")
    if repository.count("/") != 1 or not all(repository.split("/")):
        raise _fail("the repository must be owner/name (--repo or GITHUB_REPOSITORY)")
    if out.exists():
        raise _fail(f"{out} already exists; run.json is never overwritten")
    try:
        run = fetch_run(
            repo=repository,
            name=name,
            token=token,
            commit=commit,
            branch=branch,
            api_url=os.environ.get("GITHUB_API_URL") or DEFAULT_API_URL,
            transport=transport,
        )
    except ArtifactNotFoundError as exc:
        _err.print(f"not found: {exc}")
        raise typer.Exit(code=EXIT_NO_ARTIFACT) from None
    except GitHubError as exc:
        raise _fail(str(exc)) from None
    try:
        write_run(out, run)
    except (OSError, FileExistsError) as exc:
        raise _fail(f"cannot write {out}: {exc}") from None
    _err.print(f"baseline run {run.run_id} written to {out}")
    _out.print(os.fspath(out))
