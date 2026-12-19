"""Trace resolvers: `builtin.directory`, the composite and its assembly (RSC-03, ADR-0018)."""

import asyncio
from importlib.metadata import EntryPoint
from pathlib import Path

import pytest

from magistrate.metrics.base import BuildContext, MetricParamError, Sample, Scorer, TrajectoryLookup
from magistrate.metrics.registry import MetricRegistry
from magistrate.metrics.resolve import MetricConfigError, resolve_metrics
from magistrate.plugins import EntryPointRegistry
from magistrate.traces import (
    TraceResolutionError,
    TraceResolvers,
    build_trace_resolvers,
    trace_resolver_registry,
)
from magistrate_contracts import (
    PluginContext,
    SuiteConfig,
    TraceRef,
    TraceResolverPlugin,
    Trajectory,
)
from tests.metrics.helpers import CONFIG_PATH, suite_config
from tests.trace_plugins import Resolver

GROUP = "magistrate.trace_resolvers"
REF = TraceRef(system="chronicle", id="task_01")


def write_trace(root: Path, task: str = "task_01", *, ref_id: str | None = None) -> None:
    (root / "traces").mkdir(exist_ok=True)
    document = {
        "trace_ref": {"system": "chronicle", "id": ref_id or task},
        "steps": [{"kind": "tool_call", "name": "run_tests"}],
    }
    import json

    (root / "traces" / f"{task}.json").write_text(json.dumps(document), encoding="utf-8")


def config(trace_resolvers: dict[str, object], *metrics: dict[str, object]) -> SuiteConfig:
    base = suite_config(*(metrics or ({"name": "m", "kind": "builtin.exact_match"},)))
    return SuiteConfig.model_validate(
        base.model_dump(mode="json") | {"trace_resolvers": trace_resolvers}
    )


def directory(path: str = "traces") -> dict[str, object]:
    return {"chronicle": {"kind": "builtin.directory", "params": {"path": path}}}


def build(
    root: Path,
    trace_resolvers: dict[str, object],
    registry: EntryPointRegistry | None = None,  # type: ignore[type-arg]
) -> tuple[TraceResolvers | None, list[str]]:
    resolvers, issues = build_trace_resolvers(
        config(trace_resolvers),
        config_path=CONFIG_PATH,
        root=root.resolve(),
        environ={},
        registry=registry,
    )
    return resolvers, [f"{issue.field}: {issue.message}" for issue in issues]


# ------------------------------------------------------------------ builtin.directory


def test_directory_reads_the_trajectory_file(tmp_path: Path) -> None:
    write_trace(tmp_path)
    resolvers, issues = build(tmp_path, directory())

    assert issues == []
    assert resolvers is not None
    trajectory = asyncio.run(resolvers.resolve(REF))
    assert isinstance(trajectory, Trajectory)
    assert trajectory.steps[0].name == "run_tests"


@pytest.mark.parametrize("bad_id", ["../segredo", "a/b", "..", ".", "a\\b"])
def test_directory_refuses_ids_that_leave_the_directory(tmp_path: Path, bad_id: str) -> None:
    resolvers, _ = build(tmp_path, directory())
    assert resolvers is not None

    with pytest.raises(TraceResolutionError, match="is not a file name"):
        asyncio.run(resolvers.resolve(TraceRef(system="chronicle", id=bad_id)))


def test_directory_missing_file_names_it(tmp_path: Path) -> None:
    resolvers, _ = build(tmp_path, directory())
    assert resolvers is not None

    with pytest.raises(TraceResolutionError, match=r"traces/task_02\.json"):
        asyncio.run(resolvers.resolve(TraceRef(system="chronicle", id="task_02")))


def test_directory_invalid_file_names_it_and_the_field(tmp_path: Path) -> None:
    (tmp_path / "traces").mkdir()
    (tmp_path / "traces" / "task_01.json").write_text('{"steps": []}', encoding="utf-8")
    resolvers, _ = build(tmp_path, directory())
    assert resolvers is not None

    with pytest.raises(TraceResolutionError, match=r"traces/task_01\.json: trace_ref"):
        asyncio.run(resolvers.resolve(REF))


def test_trajectory_of_another_execution_is_refused(tmp_path: Path) -> None:
    write_trace(tmp_path, "task_01", ref_id="task_99")
    resolvers, _ = build(tmp_path, directory())
    assert resolvers is not None

    with pytest.raises(TraceResolutionError, match=r"chronicle/task_99.*chronicle/task_01"):
        asyncio.run(resolvers.resolve(REF))


@pytest.mark.parametrize(
    ("params", "fragment"),
    [
        ({}, "trace_resolvers.chronicle.params.path: missing required parameter"),
        ({"path": 3}, "params.path: must be a non-empty string"),
        ({"path": "/etc"}, "params.path: path must be relative"),
        ({"path": "../out"}, "params.path: '../out' is outside"),
        ({"path": "t", "extra": 1}, "params.extra: unknown parameter"),
    ],
)
def test_directory_parameters_are_refused(
    tmp_path: Path, params: dict[str, object], fragment: str
) -> None:
    _, issues = build(tmp_path, {"chronicle": {"kind": "builtin.directory", "params": params}})

    assert any(fragment in issue for issue in issues), issues


# ------------------------------------------------------------------ the composite


def test_system_without_resolver_names_the_configured_ones() -> None:
    resolvers = TraceResolvers({"chronicle": Resolver()})

    with pytest.raises(TraceResolutionError, match=r"'langsmith'.*configured: chronicle"):
        asyncio.run(resolvers.resolve(TraceRef(system="langsmith", id="r1")))


def test_one_fetch_per_reference_even_when_concurrent() -> None:
    resolver = Resolver(delay=True)
    resolvers = TraceResolvers({"chronicle": resolver})

    async def ask() -> list[Trajectory]:
        return list(await asyncio.gather(*(resolvers.resolve(REF) for _ in range(5))))

    results = asyncio.run(ask())

    assert resolver.calls == ["task_01"]
    assert all(result is results[0] for result in results)


def test_a_failure_is_kept_for_the_run() -> None:
    class Failing:
        calls = 0

        def resolve(self, trace_ref: TraceRef, /) -> Trajectory:
            Failing.calls += 1
            msg = "store is down"
            raise ConnectionError(msg)

    resolvers = TraceResolvers({"chronicle": Failing()})

    async def ask() -> None:
        for _ in range(2):
            with pytest.raises(ConnectionError, match="store is down"):
                await resolvers.resolve(REF)

    asyncio.run(ask())

    assert Failing.calls == 1


def test_sync_resolvers_work() -> None:
    class Sync:
        def resolve(self, trace_ref: TraceRef, /) -> Trajectory:
            return Trajectory(trace_ref=trace_ref, steps=[])

    assert asyncio.run(TraceResolvers({"chronicle": Sync()}).resolve(REF)).steps == []


def test_aclose_closes_each_resolver_and_collects_failures() -> None:
    good = Resolver()

    class BadClose:
        def resolve(self, trace_ref: TraceRef, /) -> Trajectory:
            return Trajectory(trace_ref=trace_ref, steps=[])

        async def aclose(self) -> None:
            msg = "cannot close"
            raise OSError(msg)

    class SyncClose:
        closed = False

        def resolve(self, trace_ref: TraceRef, /) -> Trajectory:
            return Trajectory(trace_ref=trace_ref, steps=[])

        def aclose(self) -> None:
            SyncClose.closed = True

    resolvers = TraceResolvers({"a": BadClose(), "b": good, "c": SyncClose()})

    failures = asyncio.run(resolvers.aclose())

    assert good.closed is True
    assert SyncClose.closed is True
    assert failures == ["trace resolver a: OSError: cannot close"]


# ------------------------------------------------------------------ assembly


def test_no_trace_resolvers_means_none(tmp_path: Path) -> None:
    resolvers, issues = build(tmp_path, {})

    assert (resolvers, issues) == (None, [])


def test_unknown_kind_points_at_the_kind_field(tmp_path: Path) -> None:
    _, issues = build(tmp_path, {"chronicle": {"kind": "builtin.director"}})

    assert issues == [
        "trace_resolvers.chronicle.kind: unknown trace resolver kind 'builtin.director'; "
        "did you mean 'builtin.directory'?"
    ]


def test_plugin_param_refusal_and_build_failure() -> None:
    registry = EntryPointRegistry[TraceResolverPlugin](
        GROUP,
        "trace resolver",
        entry_points=[
            EntryPoint("acme.r", "tests.trace_plugins:plugin", GROUP),
            EntryPoint("acme.boom", "tests.trace_plugins:exploding", GROUP),
        ],
    )

    _, issues = build(
        Path("/tmp"),  # noqa: S108 - never touched
        {"a": {"kind": "acme.r"}, "b": {"kind": "acme.boom"}},
        registry,
    )

    assert issues == [
        "trace_resolvers.a.params.flag: missing required parameter",
        "trace_resolvers.b: acme.boom failed to build: RuntimeError: boom",
    ]


def test_plugin_receives_the_root_and_environment() -> None:
    seen: list[PluginContext] = []

    class Spy:
        def build(self, params: object, context: PluginContext, /) -> Resolver:
            seen.append(context)
            return Resolver()

    registry = trace_resolver_registry()
    registry._builtins["acme.spy"] = Spy()

    resolvers, issues = build(Path("/tmp"), {"x": {"kind": "acme.spy"}}, registry)  # noqa: S108

    assert issues == []
    assert resolvers is not None
    assert seen[0].environ == {}
    assert seen[0].root == Path("/tmp").resolve()  # noqa: S108


# ------------------------------------------------------------------ in the metric context


class _NeedsTrajectory:
    types = frozenset({"binary"})
    default_type = "binary"
    default_direction = "higher_is_better"
    params = None

    def build(self, params: object, context: BuildContext, /) -> Scorer:
        found = context.trace_resolver
        if found is None:
            raise MetricParamError(None, "needs trace_resolvers")
        lookup: TrajectoryLookup = found

        class Reader:
            async def score(self, sample: Sample, /) -> float:
                assert sample.outcome.trace_ref is not None
                trajectory = await lookup.resolve(sample.outcome.trace_ref)
                return float(len(trajectory.steps))

        return Reader()


def test_plugin_metric_reads_the_trajectory_through_the_context(tmp_path: Path) -> None:
    from magistrate_contracts import Case, CaseOutcome

    write_trace(tmp_path)
    cfg = config(directory(), {"name": "steps", "kind": "acme.steps", "type": "binary"})
    resolvers, issues = build_trace_resolvers(
        cfg, config_path=CONFIG_PATH, root=tmp_path.resolve(), environ={}
    )
    registry = MetricRegistry([], builtins={"acme.steps": _NeedsTrajectory()})  # type: ignore[dict-item]
    [metric] = resolve_metrics(
        cfg,
        config_path=CONFIG_PATH,
        root=tmp_path.resolve(),
        registry=registry,
        trace_resolvers=resolvers,
        extra_issues=issues,
    )
    sample = Sample(
        case=Case(id="c1", input={}),
        outcome=CaseOutcome(trace_ref=REF),
        latency_ms=1,
        repetition=0,
    )

    assert asyncio.run(_call(metric.scorer, sample)) == 1.0


async def _call(scorer: Scorer, sample: Sample) -> object:
    result = scorer.score(sample)
    import inspect

    return await result if inspect.isawaitable(result) else result


def test_metric_without_resolvers_gets_none(tmp_path: Path) -> None:
    cfg = suite_config({"name": "steps", "kind": "acme.steps", "type": "binary"})
    registry = MetricRegistry([], builtins={"acme.steps": _NeedsTrajectory()})  # type: ignore[dict-item]

    with pytest.raises(MetricConfigError, match="needs trace_resolvers"):
        resolve_metrics(cfg, config_path=CONFIG_PATH, root=tmp_path.resolve(), registry=registry)


def test_resolver_and_metric_problems_are_listed_together(tmp_path: Path) -> None:
    cfg = config(
        {"chronicle": {"kind": "builtin.directory", "params": {}}},
        {"name": "bad", "kind": "builtin.nope"},
    )
    resolvers, issues = build_trace_resolvers(
        cfg, config_path=CONFIG_PATH, root=tmp_path.resolve(), environ={}
    )

    with pytest.raises(MetricConfigError) as excinfo:
        resolve_metrics(
            cfg,
            config_path=CONFIG_PATH,
            root=tmp_path.resolve(),
            trace_resolvers=resolvers,
            extra_issues=issues,
        )

    text = str(excinfo.value)
    assert text.startswith("2 problems found")
    assert "trace_resolvers.chronicle.params.path" in text
    assert "metrics[0].kind" in text
