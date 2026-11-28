"""`magistrate github ...`: the pull request side of the CI gate (CI-02)."""

import json
import os
from pathlib import Path
from typing import Annotated

import httpx
import typer
from rich.console import Console

from magistrate.github import DEFAULT_API_URL, DEFAULT_AUTHOR, GitHubError, upsert_comment

__all__ = ["app"]

app = typer.Typer(
    name="github",
    help="Talk to GitHub from a workflow: the pull request comment of the gate.",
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
