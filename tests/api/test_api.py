"""The HTTP API (spec http-api), through `TestClient`: no server, no network."""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select
from sqlalchemy.exc import IntegrityError
from typer.testing import CliRunner

import magistrate
from magistrate.cli import app as cli_app
from magistrate.regressions import top_regressions
from magistrate_api import api as api_module
from magistrate_api.api import Settings, create_app
from magistrate_api.db import new_session
from magistrate_api.models import ComparisonRow, RunRow
from magistrate_api.projection import project_run
from magistrate_contracts import RunArtifact, StatsConfig
from tests.api.helpers import make_run, save, with_infra_error


@pytest.fixture
def artifacts(tmp_path: Path) -> Path:
    return tmp_path / "artifacts"


@pytest.fixture
def client(database_url: str, artifacts: Path, engine: Engine) -> Iterator[TestClient]:
    settings = Settings(database_url=database_url, artifacts_dir=artifacts)
    with TestClient(create_app(settings)) as test_client:
        yield test_client


def body(run: RunArtifact) -> str:
    return run.model_dump_json()


def post(client: TestClient, run: RunArtifact) -> int:
    return int(client.post("/runs", content=body(run)).status_code)


def test_health(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "ok"}


def test_new_run_is_written_then_projected(client: TestClient, artifacts: Path) -> None:
    run = make_run(1)

    response = client.post("/runs", content=body(run))

    assert response.status_code == 201
    assert response.json() == {"run_id": run.run_id, "created": True}
    stored = RunArtifact.model_validate_json((artifacts / run.run_id / "run.json").read_bytes())
    assert stored == run
    history = client.get("/suites/demo/history").json()
    assert [entry["run_id"] for entry in history["runs"]] == [run.run_id]


def test_identical_resend_is_a_noop(client: TestClient, engine: Engine) -> None:
    run = make_run(1)
    post(client, run)

    response = client.post("/runs", content=body(run))

    assert response.status_code == 200
    assert response.json()["created"] is False
    with new_session(engine) as session:
        assert session.scalar(select(func.count()).select_from(RunRow)) == 1


def test_resend_projects_a_missing_projection(
    client: TestClient, artifacts: Path, engine: Engine
) -> None:
    run = make_run(1)
    save(artifacts, run)  # artifact first, projection missing

    response = client.post("/runs", content=body(run))

    assert (response.status_code, response.json()["created"]) == (201, True)  # projected now
    with new_session(engine) as session:
        assert session.get(RunRow, run.run_id) is not None


def test_different_content_with_the_same_id_is_a_conflict(
    client: TestClient, artifacts: Path
) -> None:
    run = make_run(1)
    post(client, run)
    before = (artifacts / run.run_id / "run.json").read_bytes()

    other = run.model_copy(update={"target_version": "9.9.9"})

    assert post(client, other) == 409
    assert (artifacts / run.run_id / "run.json").read_bytes() == before


def test_conflict_with_an_artifact_that_is_not_projected(
    client: TestClient, artifacts: Path
) -> None:
    run = make_run(1)
    save(artifacts, run)

    assert post(client, run.model_copy(update={"target_version": "x"})) == 409


def test_conflict_with_an_unreadable_artifact(client: TestClient, artifacts: Path) -> None:
    run = make_run(1)
    path = artifacts / run.run_id / "run.json"
    path.parent.mkdir(parents=True)
    path.write_text("garbage", encoding="utf-8")

    assert post(client, run) == 409


def test_conflict_with_the_projection_alone(client: TestClient, artifacts: Path) -> None:
    run = make_run(1)
    post(client, run)
    (artifacts / run.run_id / "run.json").chmod(0o600)
    (artifacts / run.run_id / "run.json").unlink()

    assert post(client, run.model_copy(update={"target_version": "z"})) == 409
    assert not (artifacts / run.run_id / "run.json").exists()


@pytest.mark.parametrize("content", ["not json", "{}", '{"run_id": "x"}'])
def test_invalid_body_is_rejected(client: TestClient, artifacts: Path, content: str) -> None:
    response = client.post("/runs", content=content)

    assert response.status_code == 422
    assert isinstance(response.json()["detail"], list)
    assert not artifacts.exists() or not list(artifacts.rglob("run.json"))


def test_get_run_returns_the_artifact(client: TestClient) -> None:
    run = make_run(1)
    post(client, run)

    response = client.get(f"/runs/{run.run_id}")

    assert response.status_code == 200
    assert RunArtifact.model_validate_json(response.content) == run


@pytest.mark.parametrize("run_id", ["01M8EM30PKJ6Q6ADRG6YM7K93F", "..", "not-a-ulid"])
def test_get_unknown_run(client: TestClient, run_id: str) -> None:
    assert client.get(f"/runs/{run_id}").status_code == 404


def test_compare_equals_the_cli(client: TestClient, artifacts: Path) -> None:
    base = make_run(1, {"a": 1.0, "b": 1.0, "c": 0.5, "d": 0.2})
    head = make_run(2, {"a": 0.0, "b": 1.0, "c": 0.1, "d": 0.9}, output="changed")
    post(client, base)
    post(client, head)

    response = client.get("/compare", params={"base": base.run_id, "head": head.run_id})

    assert response.status_code == 200
    cli = CliRunner().invoke(
        cli_app,
        ["compare", str(artifacts / base.run_id), str(artifacts / head.run_id), "--json"],
    )
    expected = json.loads(cli.stdout)
    data = response.json()
    regressions = data.pop("top_regressions")
    assert data == expected
    assert [case["case_id"] for case in regressions["cases"]] == ["a", "c"]
    assert regressions["total"] == 2
    assert regressions["cases"][0]["base_trace_ref"]["id"] == "a-0"
    assert any(line.startswith("-") for line in regressions["cases"][0]["diff"])


def test_compare_is_cached_and_reused(client: TestClient, engine: Engine) -> None:
    base, head = make_run(1), make_run(2, {"a": 0.0, "b": 0.5, "c": 0.0})
    post(client, base)
    post(client, head)
    params = {"base": base.run_id, "head": head.run_id}

    first = client.get("/compare", params=params)
    with new_session(engine) as session, session.begin():
        row = session.scalars(select(ComparisonRow)).one()
        row.result = {**row.result, "marker": True}  # proves the second call reads the cache
    second = client.get("/compare", params=params)

    assert first.status_code == 200
    assert second.json()["marker"] is True


def test_compare_with_another_stats_config_is_not_a_cache_hit(
    database_url: str, artifacts: Path, engine: Engine
) -> None:
    base, head = make_run(1), make_run(2, {"a": 0.0, "b": 0.5, "c": 0.0})
    params = {"base": base.run_id, "head": head.run_id}
    for stats in (StatsConfig(), StatsConfig(confidence=0.9)):
        settings = Settings(database_url, artifacts, stats)
        with TestClient(create_app(settings)) as client:
            post(client, base)
            post(client, head)
            assert client.get("/compare", params=params).status_code == 200

    with new_session(engine) as session:
        assert session.scalar(select(func.count()).select_from(ComparisonRow)) == 2


def test_compare_without_projection_is_not_cached(
    client: TestClient, artifacts: Path, engine: Engine
) -> None:
    base, head = make_run(1), make_run(2)
    save(artifacts, base)
    save(artifacts, head)

    response = client.get("/compare", params={"base": base.run_id, "head": head.run_id})

    assert response.status_code == 200
    with new_session(engine) as session:
        assert session.scalar(select(func.count()).select_from(ComparisonRow)) == 0


def test_compare_unknown_run(client: TestClient) -> None:
    run = make_run(1)
    post(client, run)

    response = client.get("/compare", params={"base": run.run_id, "head": make_run(2).run_id})

    assert response.status_code == 404


def test_compare_needs_both_ids(client: TestClient) -> None:
    assert client.get("/compare", params={"base": "x"}).status_code == 422


def test_compare_different_suites(client: TestClient) -> None:
    base, head = make_run(1), make_run(2, suite="other")
    post(client, base)
    post(client, head)

    response = client.get("/compare", params={"base": base.run_id, "head": head.run_id})

    assert response.status_code == 422
    assert "different suites" in response.json()["detail"]


def test_history_is_chronological_with_aggregates(client: TestClient) -> None:
    runs = [make_run(i) for i in (3, 1, 2)]
    for run in runs:
        post(client, run)
    post(client, make_run(4, suite="other"))

    data = client.get("/suites/demo/history").json()

    assert [r["run_id"] for r in data["runs"]] == [make_run(i).run_id for i in (1, 2, 3)]
    first = data["runs"][0]
    assert first["metrics"]["m"] == {"mean": 0.5, "ci": None, "n": 3}
    assert first["git"]["commit"] == "abc123"
    assert first["mode"] == "live"
    assert first["totals"]["case_count"] == 3
    assert first["target_version"] == "1.2.3"
    assert first["created_at"].startswith("2026-11-01T12:01:00")


def test_history_latency_is_median_and_p95_of_every_case(client: TestClient) -> None:
    scores = {f"c{i}": 1.0 for i in range(5)}
    post(client, make_run(1, scores, latencies=[10, 20, 30, 40, 100]))
    post(client, make_run(2).model_copy(update={"cases": []}))

    runs = client.get("/suites/demo/history").json()["runs"]

    assert runs[0]["latency_ms"] == {"p50": 30.0, "p95": pytest.approx(88.0)}
    assert runs[1]["latency_ms"] is None


def test_history_latency_reads_case_results_in_batches(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(api_module, "_IN_BATCH", 2)
    batches: list[list[float]] = [[10, 20, 30], [40, 50, 60], [70, 80, 90]]
    for i, latencies in enumerate(batches, start=1):
        post(client, make_run(i, latencies=latencies))

    runs = client.get("/suites/demo/history").json()["runs"]

    assert [r["latency_ms"]["p50"] for r in runs] == [20.0, 50.0, 80.0]


def test_history_latency_counts_cases_with_an_infra_error(client: TestClient) -> None:
    post(client, with_infra_error(make_run(1, latencies=[10, 20, 30])))

    assert client.get("/suites/demo/history").json()["runs"][0]["latency_ms"]["p50"] == 20.0


def test_suites_lists_name_count_and_last_run(client: TestClient) -> None:
    for run in (make_run(1), make_run(2), make_run(3, suite="chronicle")):
        post(client, run)

    data = client.get("/suites").json()

    assert [(s["name"], s["run_count"]) for s in data["suites"]] == [("chronicle", 1), ("demo", 2)]
    assert data["suites"][1]["last_run_at"].startswith("2026-11-01T12:02:00")


def test_suites_is_empty_without_runs(client: TestClient) -> None:
    response = client.get("/suites")

    assert (response.status_code, response.json()) == (200, {"suites": []})


def test_cors_allows_the_dashboard_origin(client: TestClient) -> None:
    response = client.get("/suites", headers={"Origin": "http://localhost:3100"})

    assert response.headers["access-control-allow-origin"] == "http://localhost:3100"
    assert "access-control-allow-credentials" not in response.headers


def test_cors_ignores_an_unknown_origin(client: TestClient) -> None:
    response = client.get("/suites", headers={"Origin": "http://evil.example"})

    assert response.status_code == 200
    assert "access-control-allow-origin" not in response.headers


def test_cors_preflight_allows_reads_only(client: TestClient) -> None:
    headers = {"Origin": "http://127.0.0.1:3100", "Access-Control-Request-Method": "GET"}
    ok = client.options("/suites", headers=headers)
    post_ = client.options("/runs", headers={**headers, "Access-Control-Request-Method": "POST"})

    assert ok.status_code == 200
    assert post_.status_code == 400


def test_cors_origins_are_configurable(database_url: str, artifacts: Path) -> None:
    settings = Settings(
        database_url=database_url, artifacts_dir=artifacts, cors_origins=("http://ui.test",)
    )
    with TestClient(create_app(settings)) as other:
        allowed = other.get("/suites", headers={"Origin": "http://ui.test"})
        default = other.get("/suites", headers={"Origin": "http://localhost:3100"})

    assert allowed.headers["access-control-allow-origin"] == "http://ui.test"
    assert "access-control-allow-origin" not in default.headers


def test_history_limit_keeps_the_latest_runs(client: TestClient) -> None:
    for i in range(1, 6):
        post(client, make_run(i))

    data = client.get("/suites/demo/history", params={"limit": 2}).json()

    assert [r["run_id"] for r in data["runs"]] == [make_run(4).run_id, make_run(5).run_id]


@pytest.mark.parametrize("limit", [0, 1001])
def test_history_limit_bounds(client: TestClient, limit: int) -> None:
    assert client.get("/suites/demo/history", params={"limit": limit}).status_code == 422


def test_history_of_an_unknown_suite(client: TestClient) -> None:
    assert client.get("/suites/nope/history").status_code == 404


def test_projected_run_without_its_file_is_created(
    client: TestClient, artifacts: Path, engine: Engine
) -> None:
    run = make_run(1)
    with new_session(engine) as session, session.begin():
        project_run(session, run)  # projected, artifact missing

    response = client.post("/runs", content=body(run))

    assert (response.status_code, response.json()["created"]) == (201, True)
    assert (artifacts / run.run_id / "run.json").is_file()


def _lose_the_race(
    monkeypatch: pytest.MonkeyPatch, engine: Engine, competing: RunArtifact
) -> list[int]:
    """The first projection finds the competing run committed by someone else."""
    calls: list[int] = []
    real = project_run

    def racing(session: Any, artifact: RunArtifact) -> bool:  # noqa: ANN401
        calls.append(1)
        if len(calls) == 1:
            with new_session(engine) as other, other.begin():
                real(other, competing)
            raise IntegrityError("insert", {}, Exception("duplicate key"))
        return real(session, artifact)

    monkeypatch.setattr("magistrate_api.api.project_run", racing)
    return calls


def test_concurrent_insert_of_the_same_run_is_retried(
    client: TestClient, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = make_run(1)
    calls = _lose_the_race(monkeypatch, engine, run)

    response = client.post("/runs", content=body(run))

    assert response.status_code == 201  # this request wrote the artifact
    assert len(calls) == 2
    with new_session(engine) as session:
        assert session.scalar(select(func.count()).select_from(RunRow)) == 1


def test_concurrent_insert_of_another_content_is_a_conflict(
    client: TestClient, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = make_run(1)
    _lose_the_race(monkeypatch, engine, run.model_copy(update={"target_version": "other"}))

    assert client.post("/runs", content=body(run)).status_code == 409


def test_compare_survives_a_concurrent_cache_insert(
    client: TestClient, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    base, head = make_run(1), make_run(2, {"a": 0.0, "b": 0.5, "c": 0.0})
    post(client, base)
    post(client, head)
    real = top_regressions

    def racing(*args: Any, **kwargs: Any) -> Any:  # noqa: ANN401
        with new_session(engine) as other, other.begin():
            other.add(
                ComparisonRow(
                    base_run_id=base.run_id,
                    head_run_id=head.run_id,
                    stats_hash=api_module._stats_hash(StatsConfig()),
                    result={"competing": True},
                )
            )
        return real(*args, **kwargs)

    monkeypatch.setattr("magistrate_api.api.top_regressions", racing)

    response = client.get("/compare", params={"base": base.run_id, "head": head.run_id})

    assert response.status_code == 200
    assert "competing" not in response.json()


def test_compare_cache_misses_when_the_magistrate_version_changes(
    client: TestClient, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    base, head = make_run(1), make_run(2, {"a": 0.0, "b": 0.5, "c": 0.0})
    post(client, base)
    post(client, head)
    params = {"base": base.run_id, "head": head.run_id}

    client.get("/compare", params=params)
    monkeypatch.setattr(magistrate, "__version__", "99.0.0")
    client.get("/compare", params=params)

    with new_session(engine) as session:
        assert session.scalar(select(func.count()).select_from(ComparisonRow)) == 2


def test_compare_cache_key_includes_the_regression_limit() -> None:
    assert api_module._stats_hash(StatsConfig(), 5) != api_module._stats_hash(StatsConfig(), 6)
