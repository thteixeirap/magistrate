"""The projection of runs (spec run-store)."""

from collections.abc import Sequence
from pathlib import Path
from random import Random
from typing import Any

import pytest
from sqlalchemy import Engine, select

from magistrate.runs import write_run
from magistrate_api.db import make_engine, new_session
from magistrate_api.models import (
    Base,
    CaseResultRow,
    DatasetVersionRow,
    RunRow,
    SuiteRow,
)
from magistrate_api.projection import (
    ArtifactsDirError,
    RunConflictError,
    SchemaMissingError,
    artifact_sha256,
    project_run,
    rebuild,
    scan_artifacts,
    sync,
)
from magistrate_contracts import RunArtifact
from tests.api.helpers import HASH_A, HASH_B, make_run, save, with_infra_error


def dump(engine: Engine) -> dict[str, list[tuple[Any, ...]]]:
    """Every projected table, ordered by primary key: what 'identical' means."""
    out: dict[str, list[tuple[Any, ...]]] = {}
    with new_session(engine) as session:
        for table in ("suites", "dataset_versions", "runs", "case_results"):
            mapper = Base.metadata.tables[table]
            rows = session.execute(select(mapper).order_by(*mapper.primary_key.columns)).all()
            out[table] = [tuple(row) for row in rows]
    return out


def project(engine: Engine, *runs: RunArtifact) -> None:
    with new_session(engine) as session, session.begin():
        for run in runs:
            project_run(session, run)


def test_run_is_projected(engine: Engine) -> None:
    run = make_run(1, repetitions=2, pr=7)

    project(engine, run)

    with new_session(engine) as session:
        row = session.get(RunRow, run.run_id)
        assert row is not None
        assert (row.suite, row.git_pr, row.case_count, row.created_at) == (
            "demo",
            7,
            6,
            run.created_at,
        )
        assert row.metrics["m"]["critical"] is True
        assert row.aggregates["m"]["n"] == 3
        assert row.artifact_sha256 == artifact_sha256(run)
        cases = session.scalars(select(CaseResultRow).order_by(CaseResultRow.case_id)).all()
        assert len(cases) == 6
        assert (cases[0].status, cases[0].trace_id, cases[0].cost_usd) == ("ok", "a-0", 0.01)
        assert session.get(SuiteRow, "demo") is not None


def test_infrastructure_error_status(engine: Engine) -> None:
    run = with_infra_error(make_run(1))

    project(engine, run)

    with new_session(engine) as session:
        first = session.scalars(select(CaseResultRow).order_by(CaseResultRow.case_id)).first()
        assert first is not None
        assert (first.status, first.trace_id, first.cost_usd) == ("timeout", None, None)


def test_dataset_versions_keep_the_first_seen_date(engine: Engine) -> None:
    late = make_run(5, dataset_hash=HASH_A)
    early = make_run(2, dataset_hash=HASH_A)
    other = make_run(9, dataset_hash=HASH_B)

    project(engine, late, other)
    project(engine, early)

    with new_session(engine) as session:
        versions = {
            v.dataset_hash: v.first_seen_at for v in session.scalars(select(DatasetVersionRow))
        }
    assert versions == {HASH_A: early.created_at, HASH_B: other.created_at}


def test_same_run_twice_changes_nothing(engine: Engine) -> None:
    run = make_run(1)
    project(engine, run)
    before = dump(engine)

    with new_session(engine) as session, session.begin():
        assert project_run(session, run) is False

    assert dump(engine) == before


def test_different_content_is_a_conflict(engine: Engine) -> None:
    run = make_run(1)
    project(engine, run)
    before = dump(engine)
    changed = run.model_copy(update={"target_version": "9.9.9"})

    with pytest.raises(RunConflictError, match=run.run_id), new_session(engine) as session:
        project_run(session, changed)

    assert dump(engine) == before


def test_hash_ignores_the_formatting_of_the_file(tmp_path: Path) -> None:
    run = make_run(1)
    compact = type(run).model_validate_json(run.model_dump_json())
    pretty = type(run).model_validate_json(run.model_dump_json(indent=4))

    assert artifact_sha256(compact) == artifact_sha256(pretty) == artifact_sha256(run)


def test_sync_projects_only_the_missing_runs(engine: Engine, tmp_path: Path) -> None:
    runs = [make_run(i) for i in (1, 2, 3)]
    for run in runs:
        save(tmp_path, run)
    project(engine, *runs[:2])

    report = sync(engine, tmp_path)

    assert (report.projected, report.present, report.failed) == (1, 2, False)
    assert len(dump(engine)["runs"]) == 3


def test_sync_reports_conflicts_and_invalid_files(engine: Engine, tmp_path: Path) -> None:
    run = make_run(1)
    save(tmp_path, run)
    save(tmp_path, make_run(2))
    project(engine, run.model_copy(update={"target_version": "other"}))
    bad = tmp_path / "bad" / "run.json"
    bad.parent.mkdir()
    bad.write_text("{not json", encoding="utf-8")

    report = sync(engine, tmp_path)

    assert report.projected == 1
    assert len(report.conflicts) == 1
    assert run.run_id in report.conflicts[0]
    assert len(report.invalid) == 1
    assert str(bad) in report.invalid[0]
    assert report.failed


def test_rebuild_with_an_invalid_file_projects_the_rest(engine: Engine, tmp_path: Path) -> None:
    save(tmp_path, make_run(1))
    (tmp_path / "bad").mkdir()
    (tmp_path / "bad" / "run.json").write_text("[]", encoding="utf-8")

    report = rebuild(engine, tmp_path)

    assert (report.projected, len(report.invalid), report.failed) == (1, 1, True)


def test_commands_need_the_schema(bare_database_url: str, tmp_path: Path) -> None:
    engine = make_engine(bare_database_url)

    with pytest.raises(SchemaMissingError, match="migrate"):
        sync(engine, tmp_path)
    with pytest.raises(SchemaMissingError, match="migrate"):
        rebuild(engine, tmp_path)
    engine.dispose()


def test_rebuild_from_scratch_equals_the_incremental_projection(
    engine: Engine, tmp_path: Path
) -> None:
    """The done criterion of the roadmap: a projection rebuilt from the artifacts is identical."""
    runs = [
        make_run(1, dataset_hash=HASH_A),
        make_run(2, {"a": 0.0, "b": 1.0}, dataset_hash=HASH_B, repetitions=2),
        with_infra_error(make_run(3, dataset_hash=HASH_A)),
        make_run(4, suite="other", pr=3),
        make_run(5, dataset_hash=HASH_A),
    ]
    shuffled: Sequence[Any] = sorted(runs, key=lambda _: Random(7).random())
    Random(7).shuffle(runs)
    for run in runs:
        save(tmp_path, run)
    project(engine, *shuffled[:2])  # as the API would, one by one
    sync(engine, tmp_path)  # the rest
    incremental = dump(engine)
    assert len(incremental["runs"]) == 5

    with engine.begin() as connection:
        for table in reversed(Base.metadata.sorted_tables):
            connection.execute(table.delete())
    assert dump(engine)["runs"] == []

    rebuild(engine, tmp_path)

    assert dump(engine) == incremental


def test_rebuild_replaces_a_populated_projection(engine: Engine, tmp_path: Path) -> None:
    save(tmp_path, make_run(1))
    project(engine, make_run(1), make_run(2))  # run 2 has no artifact: it is not rebuilt

    report = rebuild(engine, tmp_path)

    assert report.projected == 1
    assert [row[0] for row in dump(engine)["runs"]] == [make_run(1).run_id]


@pytest.mark.parametrize("command", [sync, rebuild])
def test_missing_artifacts_dir_fails_before_touching_anything(
    engine: Engine,
    tmp_path: Path,
    command: Any,  # noqa: ANN401
) -> None:
    project(engine, make_run(1))
    before = dump(engine)
    plain_file = tmp_path / "file"
    plain_file.write_text("x", encoding="utf-8")

    for missing in (tmp_path / "nope", plain_file):
        with pytest.raises(ArtifactsDirError, match="artifacts directory"):
            command(engine, missing)

    assert dump(engine) == before


def test_only_run_id_slash_run_json_is_scanned(tmp_path: Path) -> None:
    run = make_run(1)
    save(tmp_path, run)
    nested = tmp_path / "deep" / run.run_id / "run.json"
    write_run(nested, run)
    renamed = tmp_path / "other-name" / "run.json"
    write_run(renamed, make_run(2))

    found, invalid = scan_artifacts(tmp_path)

    assert [path for path, _ in found] == [tmp_path / run.run_id / "run.json"]
    assert len(invalid) == 2
    assert any(str(nested) in line for line in invalid)
    assert any(str(renamed) in line and make_run(2).run_id in line for line in invalid)
