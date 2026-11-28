"""The pull request comment (spec cli, "Comentário no PR pela CLI"), against a fake GitHub API."""

import json
from dataclasses import dataclass, field
from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

from magistrate import cli_github
from magistrate.cli import app
from magistrate.github import (
    MAX_BODY,
    GitHubError,
    PostedComment,
    comment_body,
    marker,
    upsert_comment,
)

runner = CliRunner()

TOKEN = "ghs_secret-token-value"
REPO = "acme/agent"
BOT = "github-actions[bot]"


@dataclass
class FakeGitHub:
    """Issue comments of PR 7, served `per_page` at a time, recording every request."""

    comments: list[dict[str, object]] = field(default_factory=list)
    per_page: int = 2
    fail_on: dict[str, int] = field(default_factory=dict)
    requests: list[httpx.Request] = field(default_factory=list)
    next_host: str = "api.github.com"

    def add(self, body: str, login: str = BOT) -> int:
        comment_id = 100 + len(self.comments)
        self.comments.append({"id": comment_id, "body": body, "user": {"login": login}})
        return comment_id

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        assert request.headers["authorization"] == f"Bearer {TOKEN}"
        if request.method in self.fail_on:
            return httpx.Response(self.fail_on[request.method], json={"message": "Forbidden"})
        path = request.url.path
        if request.method == "GET" and path == f"/repos/{REPO}/issues/7/comments":
            page = int(request.url.params.get("page", "1"))
            start = (page - 1) * self.per_page
            chunk = self.comments[start : start + self.per_page]
            headers = {}
            if start + self.per_page < len(self.comments):
                url = f"https://{self.next_host}{path}?per_page={self.per_page}&page={page + 1}"
                headers["link"] = f'<{url}>; rel="next", <{url}>; rel="last"'
            return httpx.Response(200, json=chunk, headers=headers)
        if request.method == "POST" and path == f"/repos/{REPO}/issues/7/comments":
            comment_id = self.add(json.loads(request.content)["body"])
            return httpx.Response(
                201, json={"id": comment_id, "html_url": f"https://c/{comment_id}"}
            )
        if request.method == "PATCH" and path.startswith(f"/repos/{REPO}/issues/comments/"):
            comment_id = int(path.rsplit("/", 1)[1])
            comment = next(c for c in self.comments if c["id"] == comment_id)
            comment["body"] = json.loads(request.content)["body"]
            return httpx.Response(
                200, json={"id": comment_id, "html_url": f"https://c/{comment_id}"}
            )
        return httpx.Response(404, json={"message": "Not Found"})

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handler)

    def methods(self) -> list[str]:
        return [request.method for request in self.requests]


def post(github: FakeGitHub, body: str = "report", key: str = "suite") -> PostedComment:
    return upsert_comment(
        repo=REPO, pr=7, body=body, key=key, token=TOKEN, transport=github.transport()
    )


def test_creates_a_comment_with_the_marker() -> None:
    github = FakeGitHub()

    posted = post(github)

    assert github.methods() == ["GET", "POST"]
    assert github.comments[0]["body"] == f"{marker('suite')}\nreport"
    assert posted == PostedComment(id=100, url="https://c/100", created=True)


def test_edits_the_comment_found_on_a_later_page() -> None:
    github = FakeGitHub()
    github.add("first")
    github.add("second", login="someone")
    target = github.add(f"{marker('suite')}\nold")

    posted = post(github, "new")

    assert github.methods() == ["GET", "GET", "PATCH"]
    assert github.requests[-1].url.path.endswith(f"/comments/{target}")
    assert len(github.comments) == 3
    assert github.comments[2]["body"] == f"{marker('suite')}\nnew"
    assert not posted.created


def test_a_marker_by_another_author_is_never_edited() -> None:
    github = FakeGitHub()
    github.add(f"{marker('suite')}\nspoofed", login="mallory")

    post(github)

    assert github.methods() == ["GET", "POST"]
    assert github.comments[0]["body"] == f"{marker('suite')}\nspoofed"


def test_each_key_has_its_own_comment() -> None:
    github = FakeGitHub()
    github.add(f"{marker('other')}\nother suite")

    post(github, key="suite")

    assert github.methods() == ["GET", "POST"]


def test_next_page_on_another_host_is_not_followed() -> None:
    github = FakeGitHub(next_host="evil.example")
    github.add("a")
    github.add("b")
    github.add(f"{marker('suite')}\nold")

    post(github)

    assert [request.url.host for request in github.requests] == ["api.github.com"] * 2
    assert github.methods() == ["GET", "POST"]


def test_long_bodies_are_truncated_with_a_note() -> None:
    body = comment_body("x" * (MAX_BODY * 2), "suite")

    assert len(body) <= MAX_BODY
    assert body.startswith(marker("suite") + "\n")
    assert body.endswith("see the workflow run._\n")


def test_short_bodies_are_kept() -> None:
    assert comment_body("short", "k") == f"{marker('k')}\nshort"


def test_marker_cannot_close_the_html_comment() -> None:
    assert marker("a-->b") == "<!-- magistrate:comment:a-b -->"


def test_api_error_names_the_status_and_hides_the_token() -> None:
    github = FakeGitHub(fail_on={"POST": 403})

    with pytest.raises(GitHubError) as caught:
        post(github)

    message = str(caught.value)
    assert message == f"POST /repos/{REPO}/issues/7/comments answered 403: Forbidden"
    assert TOKEN not in message


def test_network_error_is_a_github_error() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    with pytest.raises(GitHubError, match="cannot reach"):
        upsert_comment(
            repo=REPO, pr=7, body="b", key="k", token=TOKEN, transport=httpx.MockTransport(refuse)
        )


def test_error_without_a_json_message() -> None:
    def broken(request: httpx.Request) -> httpx.Response:
        return httpx.Response(502, text="<html>bad gateway</html>")

    with pytest.raises(GitHubError, match=r"answered 502$"):
        upsert_comment(
            repo=REPO, pr=7, body="b", key="k", token=TOKEN, transport=httpx.MockTransport(broken)
        )


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, text="<html>sign in</html>"),
        httpx.Response(200, json={"not": "a list"}),
    ],
)
def test_unexpected_answer_is_a_github_error(response: httpx.Response) -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        return response

    with pytest.raises(GitHubError, match="unexpected answer"):
        upsert_comment(
            repo=REPO, pr=7, body="b", key="k", token=TOKEN, transport=httpx.MockTransport(answer)
        )


# ------------------------------------------------------------------------------------- the CLI


@pytest.fixture
def github(monkeypatch: pytest.MonkeyPatch) -> FakeGitHub:
    fake = FakeGitHub()
    monkeypatch.setattr(cli_github, "transport", fake.transport())
    monkeypatch.setenv("GITHUB_TOKEN", TOKEN)
    monkeypatch.setenv("GITHUB_REPOSITORY", REPO)
    monkeypatch.delenv("GITHUB_API_URL", raising=False)
    monkeypatch.delenv("GITHUB_EVENT_PATH", raising=False)
    return fake


def body_file(tmp_path: Path, text: str = "## report\n") -> Path:
    path = tmp_path / "body.md"
    path.write_text(text, encoding="utf-8")
    return path


def test_cli_creates_then_updates(github: FakeGitHub, tmp_path: Path) -> None:
    args = ["github", "comment", "--body-file", str(body_file(tmp_path)), "--key", "s", "--pr", "7"]

    first = runner.invoke(app, args)
    second = runner.invoke(app, args)

    assert first.exit_code == 0, first.output
    assert second.exit_code == 0, second.output
    assert first.stdout.strip() == "https://c/100"
    assert "comment created on acme/agent#7" in first.stderr
    assert "comment updated on acme/agent#7" in second.stderr
    assert len(github.comments) == 1


def test_cli_reads_the_pr_from_the_event(
    github: FakeGitHub, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    event = tmp_path / "event.json"
    event.write_text(json.dumps({"pull_request": {"number": 7}}), encoding="utf-8")
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(event))

    result = runner.invoke(
        app, ["github", "comment", "--body-file", str(body_file(tmp_path)), "--key", "s"]
    )

    assert result.exit_code == 0, result.output
    assert len(github.comments) == 1


def test_cli_uses_the_api_url(
    github: FakeGitHub, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GITHUB_API_URL", "https://ghe.example/api/v3")

    runner.invoke(
        app, ["github", "comment", "--body-file", str(body_file(tmp_path)), "-k", "s", "--pr", "7"]
    )

    assert github.requests[0].url.host == "ghe.example"


@pytest.mark.parametrize(
    ("event", "message"),
    [
        (None, "pass --pr or set GITHUB_EVENT_PATH"),
        ({"push": {}}, "is not a pull request"),
        ("not json", "cannot read the event"),
    ],
)
def test_cli_without_a_pr(
    github: FakeGitHub,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    event: object,
    message: str,
) -> None:
    if event is not None:
        path = tmp_path / "event.json"
        path.write_text(event if isinstance(event, str) else json.dumps(event), encoding="utf-8")
        monkeypatch.setenv("GITHUB_EVENT_PATH", str(path))

    result = runner.invoke(
        app, ["github", "comment", "--body-file", str(body_file(tmp_path)), "--key", "s"]
    )

    assert result.exit_code == 1
    assert message in result.stderr
    assert github.requests == []


def test_cli_without_a_token(
    github: FakeGitHub, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("GITHUB_TOKEN")

    result = runner.invoke(
        app, ["github", "comment", "--body-file", str(body_file(tmp_path)), "-k", "s", "--pr", "7"]
    )

    assert result.exit_code == 1
    assert "GITHUB_TOKEN is not set" in result.stderr
    assert github.requests == []


@pytest.mark.parametrize("repo", ["", "acme", "acme/", "a/b/c"])
def test_cli_with_a_bad_repository(
    github: FakeGitHub, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, repo: str
) -> None:
    monkeypatch.setenv("GITHUB_REPOSITORY", repo)

    result = runner.invoke(
        app, ["github", "comment", "--body-file", str(body_file(tmp_path)), "-k", "s", "--pr", "7"]
    )

    assert result.exit_code == 1
    assert "owner/name" in result.stderr


def test_cli_with_a_missing_body(github: FakeGitHub, tmp_path: Path) -> None:
    result = runner.invoke(
        app, ["github", "comment", "--body-file", str(tmp_path / "nope.md"), "-k", "s", "--pr", "7"]
    )

    assert result.exit_code == 1
    assert "cannot read" in result.stderr
    assert github.requests == []


def test_cli_with_an_empty_key(github: FakeGitHub, tmp_path: Path) -> None:
    result = runner.invoke(
        app, ["github", "comment", "--body-file", str(body_file(tmp_path)), "-k", " ", "--pr", "7"]
    )

    assert result.exit_code == 1


def test_cli_api_refusal(github: FakeGitHub, tmp_path: Path) -> None:
    github.fail_on["POST"] = 403

    result = runner.invoke(
        app, ["github", "comment", "--body-file", str(body_file(tmp_path)), "-k", "s", "--pr", "7"]
    )

    assert result.exit_code == 1
    assert "403" in result.stderr
    assert TOKEN not in result.output


def test_cli_missing_options_is_a_usage_error() -> None:
    assert runner.invoke(app, ["github", "comment"]).exit_code == 2
