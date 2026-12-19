"""Plugin objects loaded by entry point in the tests of `magistrate.plugins` and `traces`."""

from collections.abc import Mapping

from pydantic import JsonValue

from magistrate_contracts import (
    PluginContext,
    PluginParamError,
    TraceRef,
    Trajectory,
    TrajectoryStep,
)


class Resolver:
    def __init__(self, delay: bool = False) -> None:
        self.calls: list[str] = []
        self.closed = False
        self.delay = delay

    async def resolve(self, trace_ref: TraceRef, /) -> Trajectory:
        import asyncio

        self.calls.append(trace_ref.id)
        if self.delay:
            await asyncio.sleep(0.01)
        return Trajectory(
            trace_ref=trace_ref, steps=[TrajectoryStep(kind="tool_call", name="run_tests")]
        )

    async def aclose(self) -> None:
        self.closed = True


class Plugin:
    def build(self, params: Mapping[str, JsonValue], context: PluginContext, /) -> Resolver:
        if "flag" not in params:
            raise PluginParamError("flag", "missing required parameter")
        return Resolver()


plugin = Plugin()
not_a_plugin = object()


class AsClass:
    def build(self, params: Mapping[str, JsonValue], context: PluginContext, /) -> Resolver:
        return Resolver()


class Exploding:
    def build(self, params: Mapping[str, JsonValue], context: PluginContext, /) -> Resolver:
        msg = "boom"
        raise RuntimeError(msg)


exploding = Exploding()
