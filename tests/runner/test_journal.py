"""The journal and the resumption of a run (RUN-10, ADR-0012 D4)."""

import asyncio
import json
import random
from dataclasses import asdict, replace
from datetime import UTC, datetime
from pathlib import Path

import pytest

from magistrate.runner.execute import run_suite
from magistrate.runner.journal import (
    JournalError,
    JournalHeader,
    JournalWriter,
    journal_path,
    read_journal,
    remove_journal,
    resolve_journal,
)
from magistrate_contracts import CaseOutcome, CaseResult, RunArtifact
from tests.runner.helpers import FakeClock, FakeTarget, fake_factory, make_cases, make_suite

HEADER = JournalHeader(
    run_id="01JDX3M4Q8Z5K7N2P9R6T0VWYB",
    created_at=datetime(2026, 11, 25, 12, 0, tzinfo=UTC),
    suite="demo",
    config_hash="sha256:" + "a" * 64,
    dataset_hash="sha256:" + "b" * 64,
    mode="live",
    baseline_run_id=None,
    target_version=None,
)


def result(case_id: str, repetition: int = 0) -> CaseResult:
    return CaseResult(
        case_id=case_id,
        repetition=repetition,
        outcome=CaseOutcome(case_id=case_id, output={"x": 1}),
        latency_ms=5.0,
    )


def write(path: Path, results: list[CaseResult], *segments: float) -> None:
    writer = JournalWriter(path, HEADER)
    for item in results:
        writer.add_result(item)
    for seconds in segments:
        writer.add_segment(seconds)
    writer.close()


def test_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "journal.jsonl"
    write(path, [result("a"), result("b", 1)], 1.5, 2.0)

    state = read_journal(path)

    assert state.header == HEADER
    assert state.results == [result("a"), result("b", 1)]
    assert state.duration_s == pytest.approx(3.5)


def test_truncated_last_line_is_ignored_and_resumed_over(tmp_path: Path) -> None:
    path = tmp_path / "journal.jsonl"
    write(path, [result("a")])
    with path.open("a", encoding="utf-8") as stream:
        stream.write('{"result": {"case_id": "b", "repe')

    state = read_journal(path)
    assert [r.case_id for r in state.results] == ["a"]

    writer = JournalWriter(path, HEADER, resume_size=state.size)
    writer.add_result(result("c"))
    writer.close()
    assert [r.case_id for r in read_journal(path).results] == ["a", "c"]


def test_bad_line_in_the_middle_is_an_error(tmp_path: Path) -> None:
    path = tmp_path / "journal.jsonl"
    write(path, [result("a")])
    lines = path.read_text(encoding="utf-8").splitlines()
    path.write_text("\n".join([lines[0], "{broken", lines[1]]) + "\n", encoding="utf-8")

    with pytest.raises(JournalError, match="line 2"):
        read_journal(path)


def test_unknown_version_is_an_error(tmp_path: Path) -> None:
    path = tmp_path / "journal.jsonl"
    path.write_text(json.dumps(HEADER.to_json() | {"journal": 2}) + "\n", encoding="utf-8")

    with pytest.raises(JournalError, match="version"):
        read_journal(path)


def test_missing_journal(tmp_path: Path) -> None:
    with pytest.raises(JournalError):
        read_journal(tmp_path / "nope.jsonl")
    with pytest.raises(JournalError, match="no journal"):
        resolve_journal("01JDX3M4Q8Z5K7N2P9R6T0VWYB", tmp_path)


def test_resolve_by_id_directory_and_file(tmp_path: Path) -> None:
    path = journal_path(tmp_path, HEADER.run_id)
    write(path, [])

    assert resolve_journal(HEADER.run_id, tmp_path) == path
    assert resolve_journal(str(path.parent), tmp_path / "other") == path
    assert resolve_journal(str(path), tmp_path / "other") == path


def test_check_names_the_field_that_differs(tmp_path: Path) -> None:
    path = tmp_path / "journal.jsonl"
    write(path, [])
    state = read_journal(path)

    state.check(HEADER)
    for name, value in {
        "dataset_hash": "sha256:" + "c" * 64,
        "mode": "hybrid",
        "target_version": "v2",
        "baseline_run_id": "01JDX3M4Q8Z5K7N2P9R6T0VWYC",
    }.items():
        other = JournalHeader(**({**asdict(HEADER), name: value}))
        with pytest.raises(JournalError, match=name):
            state.check(other)


def test_remove_deletes_the_directory_when_empty(tmp_path: Path) -> None:
    path = journal_path(tmp_path, HEADER.run_id)
    write(path, [])

    remove_journal(path)

    assert not path.parent.exists()


def test_remove_keeps_a_directory_with_a_run(tmp_path: Path) -> None:
    path = journal_path(tmp_path, HEADER.run_id)
    write(path, [])
    (path.parent / "run.json").write_text("{}", encoding="utf-8")

    remove_journal(path)

    assert not path.exists()
    assert (path.parent / "run.json").exists()


# ------------------------------------------------------------------ run_suite


class Interrupt(BaseException):
    """Stands for Ctrl-C: the run is cancelled after N pairs."""


def execute(
    target: FakeTarget,
    runs_dir: Path,
    *,
    cases: int = 10,
    dataset_hash: str | None = None,
    resume: str | None = None,
    on_result: object = None,
    version: str | None = None,
    clock: FakeClock | None = None,
) -> RunArtifact:
    suite = make_suite(make_cases(cases), run={"concurrency": 1})
    if dataset_hash is not None:
        suite = replace(suite, dataset=replace(suite.dataset, hash=dataset_hash))
    state = read_journal(resolve_journal(resume, runs_dir)) if resume else None
    return asyncio.run(
        run_suite(
            suite,
            environ={},
            clock=clock or FakeClock(),
            rng=random.Random(0),
            target_factory=fake_factory(target),
            runs_dir=runs_dir,
            resume=state,
            on_result=on_result,  # type: ignore[arg-type]
            target_version=version,
        )
    )


def interrupted_run(tmp_path: Path, after: int = 4) -> str:
    seen: list[str] = []

    def stop_after(pair: object) -> None:
        seen.append("pair")
        if len(seen) == after:
            raise Interrupt

    with pytest.raises((Interrupt, BaseExceptionGroup)):
        execute(FakeTarget(), tmp_path, on_result=stop_after)
    [directory] = list(tmp_path.iterdir())
    return directory.name


def test_interrupted_run_is_resumed_with_the_missing_pairs(tmp_path: Path) -> None:
    run_id = interrupted_run(tmp_path)
    assert len(read_journal(journal_path(tmp_path, run_id)).results) == 4
    target = FakeTarget()

    artifact = execute(target, tmp_path, resume=run_id)

    assert artifact.run_id == run_id
    assert len(target.requests) == 6
    assert len(artifact.cases) == 10
    assert {case.case_id for case in artifact.cases} == {f"c{i}" for i in range(10)}
    assert all("exact" in case.scores for case in artifact.cases)


def test_resumed_duration_is_the_sum_of_the_segments(tmp_path: Path) -> None:
    run_id = interrupted_run(tmp_path)
    path = journal_path(tmp_path, run_id)
    with path.open("a", encoding="utf-8") as stream:
        stream.write('{"segment_s":10.0}\n')
    first = read_journal(path).duration_s

    artifact = execute(FakeTarget(), tmp_path, resume=run_id)

    assert artifact.totals.duration_s == pytest.approx(first + 0.0)
    assert first >= 10.0


def test_resume_over_a_different_dataset_is_refused(tmp_path: Path) -> None:
    run_id = interrupted_run(tmp_path)
    target = FakeTarget()

    with pytest.raises(JournalError, match="dataset_hash"):
        execute(target, tmp_path, resume=run_id, dataset_hash="sha256:" + "9" * 64)

    assert target.requests == []


def test_resume_with_another_target_version_is_refused(tmp_path: Path) -> None:
    run_id = interrupted_run(tmp_path)

    with pytest.raises(JournalError, match="target_version"):
        execute(FakeTarget(), tmp_path, resume=run_id, version="v9")


def test_the_journal_is_left_for_the_caller_and_has_every_pair(tmp_path: Path) -> None:
    artifact = execute(FakeTarget(), tmp_path, cases=3)

    state = read_journal(journal_path(tmp_path, artifact.run_id))
    assert len(state.results) == 3
    assert state.header.run_id == artifact.run_id
    assert state.header.created_at == artifact.created_at


def test_infra_failures_are_not_redone_on_resume(tmp_path: Path) -> None:
    from magistrate_contracts import InfraFailure

    suite = make_suite(make_cases(2), run={"retries": 0})
    target = FakeTarget(lambda request, attempt: InfraFailure("down"))
    asyncio.run(
        run_suite(
            suite,
            environ={},
            clock=FakeClock(),
            rng=random.Random(0),
            target_factory=fake_factory(target),
            runs_dir=tmp_path,
        )
    )
    [directory] = list(tmp_path.iterdir())
    state = read_journal(directory / "journal.jsonl")
    again = FakeTarget()

    artifact = asyncio.run(
        run_suite(
            suite,
            environ={},
            clock=FakeClock(),
            rng=random.Random(0),
            target_factory=fake_factory(again),
            runs_dir=tmp_path,
            resume=state,
        )
    )

    assert again.requests == []
    assert all(case.infra_error is not None for case in artifact.cases)
