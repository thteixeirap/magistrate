"""One comment per key on a GitHub pull request, created or edited in place (CI-02).

A small client over the REST API. The comment carries an invisible marker with the key; only a
comment that has the marker *and* was written by the expected author is edited, so nobody can
paste the marker into their own comment and have it overwritten. The transport is injectable,
so the tests never reach the network.
"""

import re
from dataclasses import dataclass

import httpx

__all__ = [
    "DEFAULT_API_URL",
    "DEFAULT_AUTHOR",
    "MAX_BODY",
    "GitHubError",
    "PostedComment",
    "comment_body",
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


class GitHubError(RuntimeError):
    """The API answered with an error. The message never carries the token."""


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
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "magistrate",
    }
    text = comment_body(body, key)
    with httpx.Client(
        base_url=api_url.rstrip("/"), headers=headers, timeout=_TIMEOUT, transport=transport
    ) as client:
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
