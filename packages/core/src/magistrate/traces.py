"""Trace resolution: from a `trace_ref` to the trajectory of the execution (RSC-03, ADR-0018).

`build_trace_resolvers` builds one resolver per source system of the suite config, before the
first case; `TraceResolvers` picks the resolver by the `system` of the reference and fetches
each reference at most once per run, however many metrics and pairs ask for it at the same time.
"""

import asyncio
import inspect
import os
from collections.abc import Awaitable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from pydantic import JsonValue, ValidationError

from magistrate.datasets._paths import is_absolute
from magistrate.datasets.errors import Issue
from magistrate.plugins import EntryPointRegistry, PluginKindError
from magistrate_contracts import (
    PluginContext,
    PluginParamError,
    SuiteConfig,
    TraceRef,
    TraceResolver,
    TraceResolverPlugin,
    Trajectory,
)

__all__ = [
    "DIRECTORY",
    "DirectoryResolver",
    "TraceResolutionError",
    "TraceResolvers",
    "build_trace_resolvers",
    "trace_resolver_registry",
]

ENTRY_POINT_GROUP = "magistrate.trace_resolvers"


class TraceResolutionError(Exception):
    """The trajectory of a reference cannot be fetched; the message says why."""


class DirectoryResolver:
    """Reads `<path>/<id>.json`, a `trajectory.v1` document."""

    def __init__(self, directory: Path, shown: str) -> None:
        self._directory = directory
        self._shown = shown

    def resolve(self, trace_ref: TraceRef, /) -> Trajectory:
        name = trace_ref.id
        if name in {".", ".."} or "/" in name or "\\" in name or "\0" in name:
            msg = f"trace id {name!r} is not a file name"
            raise TraceResolutionError(msg)
        shown = f"{self._shown.rstrip('/')}/{name}.json"
        try:
            text = (self._directory / f"{name}.json").read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            reason = exc.strerror if isinstance(exc, OSError) and exc.strerror else str(exc)
            msg = f"cannot read {shown}: {reason}"
            raise TraceResolutionError(msg) from None
        try:
            return Trajectory.model_validate_json(text)
        except ValidationError as exc:
            first = exc.errors(include_url=False)[0]
            where = ".".join(str(part) for part in first["loc"])
            msg = f"{shown}: {where + ': ' if where else ''}{first['msg']}"
            raise TraceResolutionError(msg) from None


class _DirectoryPlugin:
    """`builtin.directory`: parameter `path`, relative to the config directory."""

    def build(
        self, params: Mapping[str, JsonValue], context: PluginContext, /
    ) -> DirectoryResolver:
        for key in params:
            if key != "path":
                raise PluginParamError(key, "unknown parameter")
        raw = params.get("path")
        if raw is None:
            raise PluginParamError("path", "missing required parameter")
        if not isinstance(raw, str) or not raw:
            raise PluginParamError("path", "must be a non-empty string")
        if is_absolute(raw):
            raise PluginParamError(
                "path", f"path must be relative to the config directory, got {raw!r}"
            )
        directory = Path(os.path.normpath(context.root / raw))
        if not directory.is_relative_to(context.root):
            raise PluginParamError(
                "path", f"{raw!r} is outside the config directory ({context.root})"
            )
        return DirectoryResolver(directory, raw)


DIRECTORY = _DirectoryPlugin()


def trace_resolver_registry() -> EntryPointRegistry[TraceResolverPlugin]:
    return EntryPointRegistry(
        ENTRY_POINT_GROUP,
        "trace resolver",
        builtins={"builtin.directory": DIRECTORY},
    )


class TraceResolvers:
    """One resolver per source system; each reference is fetched once per run (D5)."""

    def __init__(self, resolvers: Mapping[str, TraceResolver]) -> None:
        self._resolvers = dict(resolvers)
        self._fetches: dict[tuple[str, str], asyncio.Task[Trajectory]] = {}

    @property
    def systems(self) -> list[str]:
        return sorted(self._resolvers)

    async def resolve(self, trace_ref: TraceRef, /) -> Trajectory:
        """The trajectory of `trace_ref`; the same task (and failure) for repeated asks."""
        key = (trace_ref.system, trace_ref.id)
        task = self._fetches.get(key)
        if task is None:
            task = asyncio.ensure_future(self._fetch(trace_ref))
            self._fetches[key] = task
        # Shielded: one caller giving up must not cancel the fetch the others wait for.
        return await asyncio.shield(task)

    async def _fetch(self, trace_ref: TraceRef) -> Trajectory:
        resolver = self._resolvers.get(trace_ref.system)
        if resolver is None:
            configured = ", ".join(self.systems) or "none"
            msg = f"no trace resolver for system {trace_ref.system!r} (configured: {configured})"
            raise TraceResolutionError(msg)
        result = resolver.resolve(trace_ref)
        trajectory = await result if inspect.isawaitable(result) else result
        got = trajectory.trace_ref
        if (got.system, got.id) != (trace_ref.system, trace_ref.id):
            msg = (
                f"resolver for {trace_ref.system!r} returned the trajectory of "
                f"{got.system}/{got.id}, not of {trace_ref.system}/{trace_ref.id}"
            )
            raise TraceResolutionError(msg)
        return trajectory

    async def aclose(self) -> list[str]:
        """Close every resolver once; failures are returned as messages, never raised."""
        for fetch in self._fetches.values():
            if not fetch.done():
                fetch.cancel()
        failures = []
        for system, resolver in self._resolvers.items():
            close = getattr(resolver, "aclose", None)
            if close is None:
                continue
            try:
                result = close()
                if inspect.isawaitable(result):
                    await cast("Awaitable[object]", result)
            except Exception as exc:
                failures.append(f"trace resolver {system}: {type(exc).__name__}: {exc}")
        return failures


@dataclass(frozen=True, slots=True)
class _Located:
    config_path: Path
    system: str

    def issue(self, suffix: str, message: str) -> Issue:
        field = f"trace_resolvers.{self.system}" + (f".{suffix}" if suffix else "")
        return Issue(file=self.config_path, field=field, message=message)


def build_trace_resolvers(
    config: SuiteConfig,
    *,
    config_path: Path,
    root: Path,
    environ: Mapping[str, str] | None = None,
    registry: EntryPointRegistry[TraceResolverPlugin] | None = None,
) -> tuple[TraceResolvers | None, list[Issue]]:
    """The resolvers of the suite and every problem found (`None` without `trace_resolvers`).

    The composite holds what did build even when there are problems: the caller closes it.
    """
    if not config.trace_resolvers:
        return None, []
    registry = registry if registry is not None else trace_resolver_registry()
    context = PluginContext(root=root, environ=os.environ if environ is None else environ)
    built: dict[str, TraceResolver] = {}
    issues: list[Issue] = []
    for system, entry in config.trace_resolvers.items():
        where = _Located(config_path, system)
        try:
            plugin = registry.get(entry.kind)
        except PluginKindError as exc:
            issues.append(where.issue("kind", str(exc)))
            continue
        try:
            built[system] = plugin.build(entry.params, context)
        except PluginParamError as exc:
            suffix = f"params.{exc.param}" if exc.param else ""
            issues.append(where.issue(suffix, exc.message))
        except Exception as exc:
            msg = f"{entry.kind} failed to build: {type(exc).__name__}: {exc}"
            issues.append(where.issue("", msg))
    return TraceResolvers(built), issues
