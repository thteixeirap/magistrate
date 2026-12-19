"""Plugin protocols for trace resolution and run import (RSC-03, DS-07, ADR-0018).

A system such as Chronicle implements these with this package alone and registers them under
the `magistrate.trace_resolvers` and `magistrate.importers` entry point groups. The protocols
are structural: implementing them needs no import of this module (it helps type checkers).
"""

from collections.abc import Awaitable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from pydantic import JsonValue

from magistrate_contracts.protocol import TraceRef
from magistrate_contracts.recorded import RecordedExecution
from magistrate_contracts.trajectory import Trajectory

__all__ = [
    "PluginContext",
    "PluginParamError",
    "RunImporter",
    "RunImporterPlugin",
    "TraceResolver",
    "TraceResolverPlugin",
]


@dataclass(frozen=True, slots=True)
class PluginContext:
    """What `build` may need besides the parameters."""

    root: Path
    """The directory of the suite config (or the working directory for an import)."""
    environ: Mapping[str, str]
    """The environment (API keys, base URLs)."""


class PluginParamError(Exception):
    """A parameter that cannot be used; `param` names it, or is `None` for the plugin as a whole."""

    def __init__(self, param: str | None, message: str) -> None:
        super().__init__(message)
        self.param = param
        self.message = message


class TraceResolver(Protocol):
    """Fetches the trajectory a `trace_ref` points to. May also define `async def aclose()`."""

    def resolve(self, trace_ref: TraceRef, /) -> Trajectory | Awaitable[Trajectory]: ...


class TraceResolverPlugin(Protocol):
    """What a `kind` under the `magistrate.trace_resolvers` entry point group provides."""

    def build(self, params: Mapping[str, JsonValue], context: PluginContext, /) -> TraceResolver:
        """Validate `params` and prepare a resolver; raises `PluginParamError`."""
        ...


class RunImporter(Protocol):
    """Lists the executions to import."""

    def executions(self) -> Iterable[RecordedExecution]: ...


class RunImporterPlugin(Protocol):
    """What a `kind` under the `magistrate.importers` entry point group provides."""

    def build(self, params: Mapping[str, JsonValue], context: PluginContext, /) -> RunImporter:
        """Validate `params` and prepare an importer; raises `PluginParamError`."""
        ...
