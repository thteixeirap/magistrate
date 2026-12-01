"""One comment per key on a GitHub pull request, created or edited in place (CI-02).

A small client over the REST API. The comment carries an invisible marker with the key; only a
comment that has the marker *and* was written by the expected author is edited, so nobody can
paste the marker into their own comment and have it overwritten. The transport is injectable,
so the tests never reach the network.
"""

import io
import re
import zipfile
from dataclasses import dataclass

import httpx
from pydantic import ValidationError

from magistrate_contracts import RunArtifact

__all__ = [
    "DEFAULT_API_URL",
    "DEFAULT_AUTHOR",
    "MAX_ARCHIVE_BYTES",
    "MAX_BODY",
    "MAX_RUN_BYTES",
    "ArtifactNotFoundError",
    "GitHubError",
    "PostedComment",
    "comment_body",
    "fetch_run",
    "marker",
    "upsert_comment",
]

DEFAULT_API_URL = "https://api.github.com"
DEFAULT_AUTHOR = "github-actions[bot]"
"""The identity of the workflow's `GITHUB_TOKEN`."""

MAX_BODY = 65_000
"""GitHub rejects comments over 65 536 characters; the rest is room for the marker and note."""

TRUNCATED_NOTE = "\n\n_The report was truncated to fit a GitHub comment; see the workflow run._\n"

_NEXT = re.compile(r'<([^>]+)>;\s*rel="next"')
_TIMEOUT = httpx.Timeout(30.0)


MAX_RUN_BYTES = 64 * 1024 * 1024
"""The largest `run.json` read out of a downloaded artifact."""


MAX_ARCHIVE_BYTES = 256 * 1024 * 1024
"""The largest artifact zip downloaded."""


class GitHubError(RuntimeError):
    """The API answered with an error. The message never carries the token."""


class ArtifactNotFoundError(GitHubError):
    """No workflow artifact with that name (or only expired ones): an expected absence."""


@dataclass(frozen=True, slots=True)
class PostedComment:
    id: int
    url: str
    created: bool
    """True when a new comment was created, False when an existing one was edited."""


def marker(key: str) -> str:
    """The invisible HTML marker of `key` (dashes collapsed, so the comment stays one comment)."""
    safe = re.sub(r"-{2,}", "-", key.replace(">", ""))
    return f"<!-- magistrate:comment:{safe} -->"


def comment_body(body: str, key: str) -> str:
    """`body` truncated to fit a comment, with the marker of `key` on the first line."""
    head = marker(key) + "\n"
    room = MAX_BODY - len(head)
    if len(body) > room:
        body = body[: room - len(TRUNCATED_NOTE)] + TRUNCATED_NOTE
    return head + body


def _check(response: httpx.Response) -> httpx.Response:
    if response.is_success:
        return response
    request = response.request
    message = ""
    try:
        data = response.json()
        if isinstance(data, dict) and isinstance(data.get("message"), str):
            message = f": {data['message']}"
    except ValueError:
        pass
    raise GitHubError(
        f"{request.method} {request.url.path} answered {response.status_code}{message}"
    )


def _client(token: str, api_url: str, transport: httpx.BaseTransport | None) -> httpx.Client:
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "magistrate",
    }
    return httpx.Client(
        base_url=api_url.rstrip("/"), headers=headers, timeout=_TIMEOUT, transport=transport
    )


def _find(
    client: httpx.Client, repo: str, pr: int, tag: str, author: str
) -> dict[str, object] | None:
    """The first comment of `author` with `tag`, across every page of the pull request."""
    url: str | None = f"/repos/{repo}/issues/{pr}/comments"
    params: dict[str, int] | None = {"per_page": 100}
    while url is not None:
        response = _check(client.get(url, params=params))
        for comment in response.json():
            user = comment.get("user") or {}
            if user.get("login") == author and tag in str(comment.get("body") or ""):
                return dict(comment)
        found = _NEXT.search(response.headers.get("link", ""))
        # Only follow pages on the API host: the token goes with every request.
        same_host = found is not None and httpx.URL(found.group(1)).host == client.base_url.host
        url, params = (found.group(1), None) if found and same_host else (None, None)
    return None


def upsert_comment(
    *,
    repo: str,
    pr: int,
    body: str,
    key: str,
    token: str,
    api_url: str = DEFAULT_API_URL,
    author: str = DEFAULT_AUTHOR,
    transport: httpx.BaseTransport | None = None,
) -> PostedComment:
    """Edit the comment of `key` on the pull request, or create it when there is none."""
    text = comment_body(body, key)
    with _client(token, api_url, transport) as client:
        try:
            existing = _find(client, repo, pr, marker(key), author)
            if existing is None:
                response = client.post(f"/repos/{repo}/issues/{pr}/comments", json={"body": text})
                created = True
            else:
                response = client.patch(
                    f"/repos/{repo}/issues/comments/{existing['id']}", json={"body": text}
                )
                created = False
            data = _check(response).json()
            return PostedComment(
                id=int(data["id"]), url=str(data.get("html_url", "")), created=created
            )
        except httpx.HTTPError as exc:
            raise GitHubError(f"cannot reach {api_url}: {type(exc).__name__}") from None
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            # A proxy's HTML page, or a body that is not what the API documents.
            raise GitHubError(
                f"unexpected answer from {api_url}: {type(exc).__name__}: {exc}"
            ) from None


def _legitimate(artifact: dict[str, object], commit: str | None, branch: str | None) -> bool:
    """Built by the wanted commit and branch, in this repository (never a fork's run)."""
    run = artifact.get("workflow_run")
    if not isinstance(run, dict):
        return False
    if run.get("head_repository_id") is None or run.get("head_repository_id") != run.get(
        "repository_id"
    ):
        return False
    if commit is not None and run.get("head_sha") != commit:
        return False
    return branch is None or run.get("head_branch") == branch


def _newest_artifact(
    client: httpx.Client,
    repo: str,
    name: str,
    commit: str | None = None,
    branch: str | None = None,
) -> dict[str, object]:
    response = _check(
        client.get(f"/repos/{repo}/actions/artifacts", params={"name": name, "per_page": 100})
    )
    listed: list[dict[str, object]] = response.json()["artifacts"]
    artifacts = [
        artifact
        for artifact in listed
        if artifact.get("name") == name
        and not artifact.get("expired")
        and _legitimate(artifact, commit, branch)
    ]
    if not artifacts:
        msg = f"no workflow artifact named {name!r} (or it has expired, or it is not trusted)"
        raise ArtifactNotFoundError(msg)
    return max(artifacts, key=lambda artifact: str(artifact.get("created_at", "")))


def _download(client: httpx.Client, url: httpx.URL, name: str) -> bytes:
    """The body of `url`, aborted when it is over `MAX_ARCHIVE_BYTES`."""
    too_big = f"the artifact {name!r} is over {MAX_ARCHIVE_BYTES // 2**20} MiB"
    with client.stream("GET", url, follow_redirects=True) as response:
        if not response.is_success:
            response.read()
            _check(response)
        declared = response.headers.get("content-length", "")
        if declared.isdigit() and int(declared) > MAX_ARCHIVE_BYTES:
            raise GitHubError(too_big)
        body = bytearray()
        for chunk in response.iter_bytes():
            body += chunk
            if len(body) > MAX_ARCHIVE_BYTES:
                raise GitHubError(too_big)
    return bytes(body)


def _run_from_zip(content: bytes, name: str) -> RunArtifact:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            runs = [
                info
                for info in archive.infolist()
                if info.filename == "run.json" or info.filename.endswith("/run.json")
            ]
            if len(runs) != 1:
                msg = f"the artifact {name!r} must hold exactly one run.json, found {len(runs)}"
                raise GitHubError(msg)
            with archive.open(runs[0]) as stream:
                data = stream.read(MAX_RUN_BYTES + 1)  # the declared size is not trusted
    except zipfile.BadZipFile:
        msg = f"the artifact {name!r} is not a valid zip file"
        raise GitHubError(msg) from None
    if len(data) > MAX_RUN_BYTES:
        msg = f"the run.json in the artifact {name!r} is over {MAX_RUN_BYTES // 2**20} MiB"
        raise GitHubError(msg)
    try:
        return RunArtifact.model_validate_json(data)
    except ValidationError as exc:
        msg = f"the run.json in the artifact {name!r} is not valid: {exc.error_count()} problem(s)"
        raise GitHubError(msg) from None


def fetch_run(
    *,
    repo: str,
    name: str,
    token: str,
    commit: str | None = None,
    branch: str | None = None,
    api_url: str = DEFAULT_API_URL,
    transport: httpx.BaseTransport | None = None,
) -> RunArtifact:
    """The `run.json` inside the newest unexpired workflow artifact called `name` (CI-04).

    Only artifacts of a run in this repository (never a fork's), of the head commit `commit` and
    of the branch `branch` count, when those are given.

    Raises `ArtifactNotFoundError` when there is none, and `GitHubError` for any other problem,
    including a `run.json` that is invalid or whose `git.commit` is not `commit`. The token goes
    only to the API host: the download redirect to the storage host does not carry it.
    """
    with _client(token, api_url, transport) as client:
        try:
            artifact = _newest_artifact(client, repo, name, commit, branch)
            url = httpx.URL(str(artifact["archive_download_url"]))
            if url.host != client.base_url.host:
                msg = f"the artifact {name!r} points to another host than the API"
                raise GitHubError(msg)
            run = _run_from_zip(_download(client, url, name), name)
        except httpx.HTTPError as exc:
            raise GitHubError(f"cannot reach {api_url}: {type(exc).__name__}") from None
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            raise GitHubError(
                f"unexpected answer from {api_url}: {type(exc).__name__}: {exc}"
            ) from None
    found = run.git.commit if run.git is not None else None
    if commit is not None and found != commit:
        msg = f"the run.json in the artifact {name!r} is of commit {found!r}, not {commit!r}"
        raise GitHubError(msg)
    return run
