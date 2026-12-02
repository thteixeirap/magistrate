"""`magistrate-api` (spec run-store, "CLI da projeção")."""

from pathlib import Path
from typing import Any

import pytest
import uvicorn
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select
from typer.testing import CliRunner

from magistrate_api import cli
from magistrate_api.db import new_session
from magistrate_api.models import RunRow
from tests.api.helpers import make_run, save

runner = CliRunner()
ALL_INTERFACES = "0.0.0.0"  # noqa: S104


def count(engine: Engine) -> int:
    with new_session(engine) as session:
        return int(session.scalar(select(func.count()).select_from(RunRow)) or 0)


def test_migrate_creates_the_schema(bare_database_url: str) -> None:
    result = runner.invoke(cli.app, ["migrate", "--database-url", bare_database_url])

    assert result.exit_code == 0, result.output
    assert "migrated" in result.stdout


def test_incremental_sync(engine: Engine, database_url: str, tmp_path: Path) -> None:
    for i in (1, 2, 3):
        save(tmp_path, make_run(i))
    first = runner.invoke(
        cli.app, ["sync", "--database-url", database_url, "--artifacts", str(tmp_path)]
    )
    save(tmp_path, make_run(4))

    second = runner.invoke(
        cli.app, ["sync", "--database-url", database_url, "--artifacts", str(tmp_path)]
    )

    assert first.exit_code == 0, first.output
    assert "3 projected, 0 already present" in first.stdout
    assert "1 projected, 3 already present" in second.stdout
    assert count(engine) == 4


def test_settings_come_from_the_environment(
    engine: Engine, database_url: str, tmp_path: Path
) -> None:
    save(tmp_path, make_run(1))

    result = runner.invoke(
        cli.app,
        ["sync"],
        env={"MAGISTRATE_DATABASE_URL": database_url, "MAGISTRATE_ARTIFACTS_DIR": str(tmp_path)},
    )

    assert result.exit_code == 0, result.output
    assert count(engine) == 1


@pytest.mark.parametrize("command", ["migrate", "sync", "rebuild", "serve"])
def test_without_a_database_url_the_exit_code_is_2(command: str) -> None:
    result = runner.invoke(cli.app, [command], env={"MAGISTRATE_DATABASE_URL": ""})

    assert result.exit_code == 2
    assert "MAGISTRATE_DATABASE_URL" in result.output


def test_a_failing_connection_does_not_leak_the_password(tmp_path: Path) -> None:
    url = "postgresql://user:secret@127.0.0.1:1/db?connect_timeout=1"

    result = runner.invoke(cli.app, ["sync", "--database-url", url, "--artifacts", str(tmp_path)])

    assert result.exit_code == 1
    assert "secret" not in result.output
    assert "cannot use the database" in result.output


def test_without_tables_the_message_says_to_migrate(bare_database_url: str, tmp_path: Path) -> None:
    result = runner.invoke(
        cli.app, ["rebuild", "--database-url", bare_database_url, "--artifacts", str(tmp_path)]
    )

    assert result.exit_code == 1
    assert "magistrate-api migrate" in result.output


def test_rebuild_with_an_invalid_file_exits_1(
    engine: Engine, database_url: str, tmp_path: Path
) -> None:
    save(tmp_path, make_run(1))
    (tmp_path / "bad").mkdir()
    (tmp_path / "bad" / "run.json").write_text("{}", encoding="utf-8")

    result = runner.invoke(
        cli.app, ["rebuild", "--database-url", database_url, "--artifacts", str(tmp_path)]
    )

    assert result.exit_code == 1
    assert "1 projected" in result.stdout
    assert "1 invalid" in result.stdout
    assert str(tmp_path / "bad" / "run.json") in result.output
    assert count(engine) == 1


def test_sync_conflict_exits_1(engine: Engine, database_url: str, tmp_path: Path) -> None:
    run = make_run(1)
    save(tmp_path, run)
    runner.invoke(cli.app, ["sync", "--database-url", database_url, "--artifacts", str(tmp_path)])
    (tmp_path / run.run_id / "run.json").chmod(0o600)
    (tmp_path / run.run_id / "run.json").write_text(
        run.model_copy(update={"target_version": "x"}).model_dump_json(), encoding="utf-8"
    )

    result = runner.invoke(
        cli.app, ["sync", "--database-url", database_url, "--artifacts", str(tmp_path)]
    )

    assert result.exit_code == 1
    assert "1 conflict(s)" in result.stdout


class FakeUvicorn:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def run(self, app: object, **kwargs: Any) -> None:  # noqa: ANN401
        self.calls.append({"app": app, **kwargs})


def test_serve_listens_on_localhost_by_default(
    database_url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeUvicorn()
    monkeypatch.setattr(uvicorn, "run", fake.run)

    result = runner.invoke(
        cli.app, ["serve", "--database-url", database_url, "--artifacts", str(tmp_path)]
    )

    assert result.exit_code == 0, result.output
    assert [(c["host"], c["port"]) for c in fake.calls] == [("127.0.0.1", 8000)]


def test_serve_takes_repeatable_cors_origins(
    database_url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeUvicorn()
    monkeypatch.setattr(uvicorn, "run", fake.run)

    result = runner.invoke(
        cli.app,
        [
            *("serve", "--database-url", database_url, "--artifacts", str(tmp_path)),
            *("--cors-origin", "http://a.test", "--cors-origin", "http://b.test"),
        ],
    )

    assert result.exit_code == 0, result.output
    with TestClient(fake.calls[0]["app"]) as client:
        for origin in ("http://a.test", "http://b.test"):
            got = client.get("/health", headers={"Origin": origin})
            assert got.headers["access-control-allow-origin"] == origin
        other = client.get("/health", headers={"Origin": "http://localhost:3100"})
        assert "access-control-allow-origin" not in other.headers


def test_serve_no_cors_allows_no_origin(
    database_url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeUvicorn()
    monkeypatch.setattr(uvicorn, "run", fake.run)

    result = runner.invoke(
        cli.app,
        ["serve", "--database-url", database_url, "--artifacts", str(tmp_path), "--no-cors"],
    )

    assert result.exit_code == 0, result.output
    with TestClient(fake.calls[0]["app"]) as client:
        got = client.get("/health", headers={"Origin": "http://localhost:3100"})
        assert "access-control-allow-origin" not in got.headers


def test_serve_takes_an_explicit_host_and_the_stats_config(
    database_url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeUvicorn()
    monkeypatch.setattr(uvicorn, "run", fake.run)
    config = tmp_path / "magistrate.yaml"
    config.write_text(
        "suite: demo\ntarget: {kind: shell, command: [x]}\ndataset: {path: cases.jsonl}\n"
        "metrics: [{name: exact, kind: builtin.exact_match}]\nstats: {confidence: 0.9}\n",
        encoding="utf-8",
    )

    result = runner.invoke(
        cli.app,
        [
            "serve",
            "--database-url",
            database_url,
            "--host",
            ALL_INTERFACES,
            "--port",
            "9000",
            "-c",
            str(config),
        ],
    )

    assert result.exit_code == 0, result.output
    assert [(c["host"], c["port"]) for c in fake.calls] == [(ALL_INTERFACES, 9000)]


def test_serve_with_an_invalid_config_exits_1(database_url: str, tmp_path: Path) -> None:
    config = tmp_path / "bad.yaml"
    config.write_text("not: [valid", encoding="utf-8")

    result = runner.invoke(cli.app, ["serve", "--database-url", database_url, "-c", str(config)])

    assert result.exit_code == 1


@pytest.mark.parametrize("command", ["sync", "rebuild"])
def test_missing_artifacts_dir_exits_1_and_keeps_the_projection(
    engine: Engine, database_url: str, tmp_path: Path, command: str
) -> None:
    save(tmp_path, make_run(1))
    runner.invoke(cli.app, ["sync", "--database-url", database_url, "--artifacts", str(tmp_path)])

    result = runner.invoke(
        cli.app,
        [command, "--database-url", database_url, "--artifacts", str(tmp_path / "missing")],
    )

    assert result.exit_code == 1
    assert "artifacts directory" in result.output
    assert count(engine) == 1
