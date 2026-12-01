"""The response cache: keys, files and its use by `run_suite` (RUN-09, ADR-0012 D1/D2)."""

import asyncio
import random
from dataclasses import replace
from pathlib import Path

import pytest

from magistrate.datasets import ResolvedRef, Suite
from magistrate.runner.cache import CacheEntry, CacheSettings, FileResponseCache, cache_key
from magistrate.runner.execute import run_suite
from magistrate_contracts import (
    CaseOutcome,
    CaseRequest,
    ExecutionMode,
    InfraFailure,
    RequestCase,
    RunArtifact,
    TargetResult,
    TraceRef,
)
from tests.runner.helpers import FakeClock, FakeTarget, echo, fake_factory, make_cases, make_suite

BASE = {
    "target": {"kind": "shell", "command": ["agent"]},
    "target_version": "v1",
    "case": {"id": "c0", "input": {"n": 0}},
    "refs": [],
    "mode": "live",
    "repetition": 0,
    "baseline_trace_ref": None,
}


def test_every_component_changes_the_key() -> None:
    base = cache_key(**BASE)  # type: ignore[arg-type]
    variants = {
        "target": {"kind": "shell", "command": ["other"]},
        "target_version": "v2",
        "case": {"id": "c0", "input": {"n": 1}},
        "refs": [["input.fixture", "fx", "sha256:aa"]],
        "mode": "replay",
        "repetition": 1,
        "baseline_trace_ref": {"system": "chronicle", "id": "t"},
    }
    keys = {base}
    for name, value in variants.items():
        key = cache_key(**(BASE | {name: value}))  # type: ignore[arg-type]
        assert key not in keys, name
        keys.add(key)


def test_key_is_stable() -> None:
    assert cache_key(**BASE) == cache_key(**dict(reversed(BASE.items())))  # type: ignore[arg-type]


def test_interpolated_secret_is_neither_in_the_key_nor_on_disk(tmp_path: Path) -> None:
    suite = make_suite(
        make_cases(2),
        target={"kind": "http", "url": "http://x", "headers": {"Authorization": "${KEY}"}},
    )
    cache = FileResponseCache(tmp_path)

    def execute(secret: str, target: FakeTarget) -> RunArtifact:
        return asyncio.run(
            run_suite(
                suite,
                environ={"KEY": secret},
                clock=FakeClock(),
                rng=random.Random(0),
                target_factory=fake_factory(target),
                cache=cache,
                target_version="v1",
            )
        )

    execute("secret-one", FakeTarget())
    second_target = FakeTarget()
    second = execute("secret-two", second_target)

    assert second_target.requests == []
    assert all(result.cached for result in second.cases)
    assert not any(b"secret" in path.read_bytes() for path in tmp_path.rglob("*.json"))


def entry() -> CacheEntry:
    return CacheEntry(CaseOutcome(case_id="c0", output={"a": 1}), latency_ms=12.5)


def test_file_cache_round_trip(tmp_path: Path) -> None:
    cache = FileResponseCache(tmp_path / "cache")
    key = "ab" + "0" * 62

    assert cache.get(key) is None
    cache.put(key, entry())

    assert (tmp_path / "cache" / "ab" / f"{key}.json").is_file()
    assert cache.get(key) == entry()
    assert not list((tmp_path / "cache").rglob("*.tmp"))


@pytest.mark.parametrize(
    "content", ["not json", "{}", '{"cache": 9}', '{"cache": 1, "outcome": 3}']
)
def test_unreadable_entry_is_absent_and_overwritten(tmp_path: Path, content: str) -> None:
    cache = FileResponseCache(tmp_path)
    key = "cd" + "0" * 62
    path = tmp_path / "cd" / f"{key}.json"
    path.parent.mkdir()
    path.write_text(content, encoding="utf-8")

    assert cache.get(key) is None
    cache.put(key, entry())
    assert cache.get(key) == entry()


def go(
    suite: Suite,
    target: FakeTarget,
    cache: FileResponseCache,
    version: str | None = "v1",
) -> RunArtifact:
    return asyncio.run(
        run_suite(
            suite,
            environ={},
            clock=FakeClock(),
            rng=random.Random(0),
            target_factory=fake_factory(target),
            cache=cache,
            target_version=version,
        )
    )


def test_second_identical_run_does_not_call_the_target(tmp_path: Path) -> None:
    suite = make_suite(make_cases(3), run={"repetitions": 2})
    cache = FileResponseCache(tmp_path)
    first_target, second_target = FakeTarget(), FakeTarget()

    first = go(suite, first_target, cache)
    second = go(suite, second_target, cache)

    assert len(first_target.requests) == 6
    assert second_target.requests == []
    assert all(not result.cached for result in first.cases)
    assert all(result.cached for result in second.cases)
    assert [r.outcome for r in second.cases] == [r.outcome for r in first.cases]
    assert [r.latency_ms for r in second.cases] == pytest.approx(
        [r.latency_ms for r in first.cases]
    )
    assert second.target_version == "v1"


def test_other_target_version_calls_the_target_again(tmp_path: Path) -> None:
    suite = make_suite(make_cases(3), run={"repetitions": 2})
    cache = FileResponseCache(tmp_path)
    go(suite, FakeTarget(), cache)
    target = FakeTarget()

    go(suite, target, cache, version="v2")

    assert len(target.requests) == 6


def test_changed_fixture_only_reruns_its_case(tmp_path: Path) -> None:
    suite = make_suite(make_cases(3))
    ref = ResolvedRef(
        case_id="c1",
        field="input.fixture",
        path="fx",
        absolute=tmp_path / "fx",
        digest="sha256:" + "1" * 64,
        files=1,
    )
    with_ref = replace(suite, dataset=replace(suite.dataset, refs=(ref,)))
    changed = replace(
        suite, dataset=replace(suite.dataset, refs=(replace(ref, digest="sha256:" + "2" * 64),))
    )
    cache = FileResponseCache(tmp_path / "cache")
    go(with_ref, FakeTarget(), cache)
    target = FakeTarget()

    go(changed, target, cache)

    assert [request.case.id for request in target.requests] == ["c1"]


def test_failures_are_not_cached_but_agent_errors_are(tmp_path: Path) -> None:
    suite = make_suite(make_cases(2), run={"retries": 0})
    cache = FileResponseCache(tmp_path)

    def script(request: CaseRequest, attempt: int) -> TargetResult:
        if request.case.id == "c0":
            return InfraFailure("down")
        return echo(request, attempt)

    go(suite, FakeTarget(script), cache)
    target = FakeTarget()
    second = go(suite, target, cache)

    assert [request.case.id for request in target.requests] == ["c0"]
    assert {r.case_id: r.cached for r in second.cases} == {"c0": False, "c1": True}


def test_cache_needs_a_target_version(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="target_version"):
        go(make_suite(make_cases(1)), FakeTarget(), FileResponseCache(tmp_path), version=None)


def test_baseline_trace_is_part_of_the_key(tmp_path: Path) -> None:
    suite = make_suite(make_cases(1))
    settings = CacheSettings.for_suite(FileResponseCache(tmp_path), suite, "v1")
    case = RequestCase.model_validate(suite.dataset.cases[0].model_dump())
    request = CaseRequest(
        run_id="01JDX3M4Q8Z5K7N2P9R6T0VWYB",
        case=case,
        mode=ExecutionMode.HYBRID,
        repetition=0,
    )
    traced = request.model_copy(update={"baseline_trace_ref": TraceRef(system="chronicle", id="t")})

    assert settings.key(request) != settings.key(traced)


def test_target_version_is_recorded_and_not_hashed(tmp_path: Path) -> None:
    suite = make_suite(make_cases(1))
    with_version = go(suite, FakeTarget(), FileResponseCache(tmp_path))
    without = asyncio.run(
        run_suite(
            suite,
            environ={},
            clock=FakeClock(),
            rng=random.Random(0),
            target_factory=fake_factory(FakeTarget()),
        )
    )

    assert with_version.target_version == "v1"
    assert without.target_version is None
    assert with_version.config_hash == without.config_hash


class BrokenCache:
    def __init__(self, *, reads: bool = False) -> None:
        self.reads = reads
        self.calls = 0

    def get(self, key: str) -> CacheEntry | None:
        if self.reads:
            raise PermissionError("denied")
        return None

    def put(self, key: str, entry: CacheEntry) -> None:
        self.calls += 1
        raise PermissionError("denied")


@pytest.mark.parametrize("reads", [False, True])
def test_a_disk_failure_of_the_cache_warns_once_and_the_run_completes(reads: bool) -> None:
    suite = make_suite(make_cases(3))
    target = FakeTarget()

    with pytest.warns(RuntimeWarning, match="response cache cannot be") as caught:
        artifact = asyncio.run(
            run_suite(
                suite,
                environ={},
                clock=FakeClock(),
                rng=random.Random(0),
                target_factory=fake_factory(target),
                cache=BrokenCache(reads=reads),
                target_version="v1",
            )
        )

    assert len(artifact.cases) == 3
    assert len(target.requests) == 3
    assert len([w for w in caught if "response cache" in str(w.message)]) == 1
