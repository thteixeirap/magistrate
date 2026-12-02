"""Writing and reading `run.json` (spec run-artifact)."""

import threading
from pathlib import Path

import pytest

from magistrate.runs import RunNotFoundError, load_run, resolve_run, write_run
from tests.stats.runs import make_run

RUN_ID = "01M8EM30PKJ6Q6ADRG6YM7K93F"


def test_written_file_is_read_only_and_valid(tmp_path: Path) -> None:
    artifact = make_run(RUN_ID, {"a": {"m": [1.0]}})
    path = tmp_path / "x" / "run.json"

    write_run(path, artifact)

    assert path.stat().st_mode & 0o777 == 0o444
    assert load_run(str(path)) == artifact
    assert not list(path.parent.glob(".*.tmp"))


def test_an_existing_file_is_never_replaced(tmp_path: Path) -> None:
    path = tmp_path / "run.json"
    write_run(path, make_run(RUN_ID, {"a": {"m": [1.0]}}))
    before = path.read_bytes()

    with pytest.raises(FileExistsError):
        write_run(path, make_run(RUN_ID, {"a": {"m": [0.0]}}))

    assert path.read_bytes() == before
    assert not list(tmp_path.glob(".*.tmp"))


def test_invalid_file_names_the_file(tmp_path: Path) -> None:
    path = tmp_path / "run.json"
    path.write_text('{"nope": 1}', encoding="utf-8")

    with pytest.raises(RunNotFoundError, match=r"run\.json is not a valid run\.json: \d+ problem"):
        load_run(str(path))


def test_resolution_by_file_directory_and_run_id(tmp_path: Path) -> None:
    runs_dir = tmp_path / "runs"
    path = runs_dir / RUN_ID / "run.json"
    write_run(path, make_run(RUN_ID, {"a": {"m": [1.0]}}))

    assert resolve_run(str(path), runs_dir) == path
    assert resolve_run(str(path.parent), runs_dir) == path
    assert resolve_run(RUN_ID, runs_dir) == path
    with pytest.raises(RunNotFoundError, match="no run found"):
        resolve_run("missing", runs_dir)


def test_concurrent_writes_of_one_path_have_one_winner(tmp_path: Path) -> None:
    artifact = make_run(RUN_ID, {"a": {"m": [1.0]}})
    path = tmp_path / "x" / "run.json"
    threads = 8
    barrier = threading.Barrier(threads)
    outcomes: list[str] = []

    def attempt() -> None:
        barrier.wait()
        try:
            write_run(path, artifact)
            outcomes.append("written")
        except FileExistsError:
            outcomes.append("exists")

    workers = [threading.Thread(target=attempt) for _ in range(threads)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join()

    assert sorted(outcomes) == ["exists"] * (threads - 1) + ["written"]
    assert load_run(str(path)) == artifact
    assert not list(path.parent.glob(".*.tmp"))
