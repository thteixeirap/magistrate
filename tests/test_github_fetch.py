"""`magistrate github fetch-run` and `fetch_run`, against a fake GitHub API (CI-04)."""

import io
import json
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

from magistrate import cli_github
from magistrate.cli import app
from magistrate.github import ArtifactNotFoundError, GitHubError, fetch_run
from magistrate_contracts import RunArtifact
from tests.contracts.helpers import load_example

runner = CliRunner()

TOKEN = "ghs_secret-token-value"
REPO = "acme/agent"
NAME = "magistrate-baseline-demo-abc123"
STORAGE = "https://pipelines.example.net"


def run_json(commit: str = "abc123") -> bytes:
    data = load_example("run.v1.json")
    data["git"] = {"commit": commit}
    return json.dumps(data).encode()


def zipped(*files: tuple[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, content in files:
            archive.writestr(name, content)
    return buffer.getvalue()


@dataclass
class FakeArtifacts:
    artifacts: list[dict[str, object]] = field(default_factory=list)
    archives: dict[int, bytes] = field(default_factory=dict)
    requests: list[httpx.Request] = field(default_factory=list)

    def add(
        self,
        archive: bytes,
        *,
        name: str = NAME,
        expired: bool = False,
        created_at: str = "2026-12-01T10:00:00Z",
        sha: str = "abc123",
        branch: str = "main",
        fork: bool = False,
    ) -> int:
        artifact_id = 10 + len(self.artifacts)
        self.artifacts.append(
            {
                "id": artifact_id,
                "name": name,
                "expired": expired,
                "created_at": created_at,
                "workflow_run": {
                    "id": 1,
                    "repository_id": 5,
                    "head_repository_id": 6 if fork else 5,
                    "head_branch": branch,
                    "head_sha": sha,
                },
                "archive_download_url": (
                    f"https://api.github.com/repos/{REPO}/actions/artifacts/{artifact_id}/zip"
                ),
            }
        )
        self.archives[artifact_id] = archive
        return artifact_id

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path
        if request.url.host == "api.github.com":
            assert request.headers["authorization"] == f"Bearer {TOKEN}"
            if path == f"/repos/{REPO}/actions/artifacts":
                name = request.url.params["name"]
                found = [a for a in self.artifacts if a["name"] == name]
                return httpx.Response(200, json={"total_count": len(found), "artifacts": found})
            if path.endswith("/zip"):
                artifact_id = int(path.split("/")[-2])
                return httpx.Response(302, headers={"location": f"{STORAGE}/blob/{artifact_id}"})
        if request.url.host == "pipelines.example.net":
            assert "authorization" not in request.headers  # the token never leaves the API host
            return httpx.Response(200, content=self.archives[int(path.split("/")[-1])])
        return httpx.Response(404, json={"message": "Not Found"})

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handler)


@pytest.fixture
def fake() -> FakeArtifacts:
    return FakeArtifacts()


def fetch(
    fake: FakeArtifacts, commit: str | None = "abc123", branch: str | None = None
) -> RunArtifact:
    return fetch_run(
        repo=REPO, name=NAME, token=TOKEN, commit=commit, branch=branch, transport=fake.transport()
    )


def test_found(fake: FakeArtifacts) -> None:
    fake.add(zipped(("run.json", run_json())))

    run = fetch(fake)

    assert run.git is not None
    assert run.git.commit == "abc123"


def test_run_json_in_a_directory_of_the_zip(fake: FakeArtifacts) -> None:
    fake.add(zipped(("out/run.json", run_json()), ("out/notes.txt", b"x")))

    assert fetch(fake).git is not None


def test_not_found(fake: FakeArtifacts) -> None:
    fake.add(zipped(("run.json", run_json())), name="other")

    with pytest.raises(ArtifactNotFoundError):
        fetch(fake)


def test_expired_is_ignored_and_the_newest_wins(fake: FakeArtifacts) -> None:
    fake.add(zipped(("run.json", run_json("old"))), created_at="2026-12-01T09:00:00Z")
    fake.add(
        zipped(("run.json", run_json("expired"))), expired=True, created_at="2026-12-02T09:00:00Z"
    )
    fake.add(zipped(("run.json", run_json("new"))), sha="new", created_at="2026-12-01T11:00:00Z")

    assert fetch(fake, commit="new").git is not None
    only_expired = FakeArtifacts()
    only_expired.add(zipped(("run.json", run_json())), expired=True)
    with pytest.raises(ArtifactNotFoundError):
        fetch(only_expired)


def test_other_commit(fake: FakeArtifacts) -> None:
    fake.add(zipped(("run.json", run_json("def456"))))

    with pytest.raises(GitHubError, match="def456"):
        fetch(fake)
    assert fetch(fake, commit=None).git is not None


@pytest.mark.parametrize(
    "files",
    [
        [("run.json", b"{}"), ("again/run.json", b"{}")],
        [("notes.txt", b"x")],
        [("run.json", b"not json")],
        [("run.json", b'{"schema_version": 1}')],
    ],
)
def test_unusable_zip_contents(fake: FakeArtifacts, files: list[tuple[str, bytes]]) -> None:
    fake.add(zipped(*files))

    with pytest.raises(GitHubError):
        fetch(fake)


def test_not_a_zip(fake: FakeArtifacts) -> None:
    fake.add(b"this is not a zip")

    with pytest.raises(GitHubError, match="zip"):
        fetch(fake)


def test_run_json_over_the_limit(fake: FakeArtifacts, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("magistrate.github.MAX_RUN_BYTES", 100)
    fake.add(zipped(("run.json", run_json())))

    with pytest.raises(GitHubError, match="MiB"):
        fetch(fake)


def test_download_host_other_than_the_api_is_refused(fake: FakeArtifacts) -> None:
    fake.add(zipped(("run.json", run_json())))
    fake.artifacts[0]["archive_download_url"] = "https://evil.example.com/zip"

    with pytest.raises(GitHubError, match="another host"):
        fetch(fake)
    assert all(request.url.host != "evil.example.com" for request in fake.requests)


def test_network_error_is_a_github_error() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route")

    with pytest.raises(GitHubError, match="cannot reach"):
        fetch_run(repo=REPO, name=NAME, token=TOKEN, transport=httpx.MockTransport(refuse))


def test_api_error_hides_the_token() -> None:
    def forbidden(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"message": "Resource not accessible by integration"})

    with pytest.raises(GitHubError) as excinfo:
        fetch_run(repo=REPO, name=NAME, token=TOKEN, transport=httpx.MockTransport(forbidden))

    assert "403" in str(excinfo.value)
    assert TOKEN not in str(excinfo.value)


# ------------------------------------------------------------------------------------- the CLI


@pytest.fixture
def cli(fake: FakeArtifacts, monkeypatch: pytest.MonkeyPatch) -> FakeArtifacts:
    monkeypatch.setattr(cli_github, "transport", fake.transport())
    monkeypatch.setenv("GITHUB_TOKEN", TOKEN)
    monkeypatch.setenv("GITHUB_REPOSITORY", REPO)
    monkeypatch.delenv("GITHUB_API_URL", raising=False)
    return fake


def args(out: Path, *extra: str) -> list[str]:
    return ["github", "fetch-run", "--name", NAME, "--out", str(out), *extra]


def test_cli_writes_the_run(cli: FakeArtifacts, tmp_path: Path) -> None:
    cli.add(zipped(("run.json", run_json())))
    out = tmp_path / "base" / "run.json"

    result = runner.invoke(app, args(out, "--commit", "abc123"))

    assert result.exit_code == 0, result.output
    assert RunArtifact.model_validate_json(out.read_text(encoding="utf-8")).git is not None
    assert TOKEN not in result.output


def test_cli_without_an_artifact_exits_with_3(cli: FakeArtifacts, tmp_path: Path) -> None:
    out = tmp_path / "run.json"

    result = runner.invoke(app, args(out))

    assert result.exit_code == 3
    assert not out.exists()


def test_cli_other_commit_exits_with_1(cli: FakeArtifacts, tmp_path: Path) -> None:
    cli.add(zipped(("run.json", run_json("def456"))))
    out = tmp_path / "run.json"

    result = runner.invoke(app, args(out, "--commit", "abc123"))

    assert result.exit_code == 1
    assert not out.exists()
    assert TOKEN not in result.output


def test_cli_two_run_jsons_exit_with_1(cli: FakeArtifacts, tmp_path: Path) -> None:
    cli.add(zipped(("a/run.json", run_json()), ("b/run.json", run_json())))

    result = runner.invoke(app, args(tmp_path / "run.json"))

    assert result.exit_code == 1


def test_cli_existing_out_is_refused(cli: FakeArtifacts, tmp_path: Path) -> None:
    cli.add(zipped(("run.json", run_json())))
    out = tmp_path / "run.json"
    out.write_text("keep", encoding="utf-8")

    result = runner.invoke(app, args(out))

    assert result.exit_code == 1
    assert out.read_text(encoding="utf-8") == "keep"


def test_cli_without_a_token(
    cli: FakeArtifacts, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("GITHUB_TOKEN")

    result = runner.invoke(app, args(tmp_path / "run.json"))

    assert result.exit_code == 1
    assert "GITHUB_TOKEN" in result.stderr


def test_cli_repo_option_and_bad_repository(
    cli: FakeArtifacts, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GITHUB_REPOSITORY", "broken")
    cli.add(zipped(("run.json", run_json())))

    bad = runner.invoke(app, args(tmp_path / "a.json"))
    good = runner.invoke(app, args(tmp_path / "b.json", "--repo", REPO))

    assert bad.exit_code == 1
    assert good.exit_code == 0, good.output


def test_fork_other_branch_and_other_commit_artifacts_are_ignored(fake: FakeArtifacts) -> None:
    fake.add(zipped(("run.json", run_json("abc123"))), created_at="2026-12-01T08:00:00Z")
    fake.add(zipped(("run.json", run_json("abc123"))), fork=True, created_at="2026-12-01T12:00:00Z")
    fake.add(
        zipped(("run.json", run_json("abc123"))), branch="evil", created_at="2026-12-01T13:00:00Z"
    )
    fake.add(
        zipped(("run.json", run_json("other"))), sha="other", created_at="2026-12-01T14:00:00Z"
    )

    run = fetch(fake, branch="main")

    assert run.git is not None
    assert run.git.commit == "abc123"
    downloads = [r for r in fake.requests if r.url.path.endswith("/zip")]
    assert [r.url.path.split("/")[-2] for r in downloads] == ["10"]


def test_only_untrusted_artifacts_is_not_found(fake: FakeArtifacts) -> None:
    fake.add(zipped(("run.json", run_json())), fork=True)
    fake.add(zipped(("run.json", run_json())), branch="evil")

    with pytest.raises(ArtifactNotFoundError):
        fetch(fake, branch="main")


def test_download_over_the_cap_is_aborted(
    fake: FakeArtifacts, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake.add(zipped(("run.json", run_json())))
    monkeypatch.setattr("magistrate.github.MAX_ARCHIVE_BYTES", 100)

    with pytest.raises(GitHubError, match="is over"):
        fetch(fake)


def test_cli_passes_the_branch(cli: FakeArtifacts, tmp_path: Path) -> None:
    cli.add(zipped(("run.json", run_json())), branch="evil")

    out = tmp_path / "run.json"
    result = runner.invoke(app, args(out, "--branch", "main"))

    assert result.exit_code == 3
    assert not out.exists()
