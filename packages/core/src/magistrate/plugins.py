"""A small registry of plugins found by entry points (trace-resolver-and-run-import D3).

Same rules as the metric registry, for plugin groups that have no parameter models: built-ins
live in a table (so the `builtin.` prefix is reserved by construction), the rest are the entry
points of one group, named after their `kind`. An entry point is loaded only when its `kind`
is asked for, so a broken plugin, or a `kind` registered by two distributions, only fails the
suites that use it.
"""

from collections.abc import Iterable, Mapping
from difflib import get_close_matches
from importlib.metadata import EntryPoint, entry_points
from typing import cast

__all__ = [
    "BUILTIN_PREFIX",
    "EntryPointRegistry",
    "PluginKindConflictError",
    "PluginKindError",
    "PluginKindLoadError",
    "UnknownPluginKindError",
]

BUILTIN_PREFIX = "builtin."
UNKNOWN_DISTRIBUTION = "?"


class PluginKindError(Exception):
    """A `kind` that cannot be used. The message names the `kind`."""

    def __init__(self, kind: str, message: str) -> None:
        super().__init__(message)
        self.kind = kind


class UnknownPluginKindError(PluginKindError):
    def __init__(self, what: str, kind: str, suggestion: str | None = None) -> None:
        hint = f"; did you mean {suggestion!r}?" if suggestion else ""
        super().__init__(kind, f"unknown {what} kind {kind!r}{hint}")


class PluginKindConflictError(PluginKindError):
    def __init__(self, what: str, kind: str, distributions: Iterable[str]) -> None:
        names = ", ".join(sorted(distributions))
        super().__init__(
            kind, f"{what} kind {kind!r} is registered by more than one package: {names}"
        )


class PluginKindLoadError(PluginKindError):
    def __init__(self, what: str, kind: str, reason: str) -> None:
        super().__init__(kind, f"cannot load {what} kind {kind!r}: {reason}")


def _distribution(entry_point: EntryPoint) -> str:
    dist = entry_point.dist
    return dist.name if dist is not None else UNKNOWN_DISTRIBUTION


def _shape_problem(obj: object) -> str | None:
    if isinstance(obj, type):
        return "is a class; register an instance"
    if not callable(getattr(obj, "build", None)):
        return "`build` must be callable"
    return None


class EntryPointRegistry[P]:
    """Built-in plugins plus the entry points of `group`, loaded on demand.

    `what` names the plugin in messages (`trace resolver`, `run importer`).
    """

    def __init__(
        self,
        group: str,
        what: str,
        *,
        builtins: Mapping[str, P] | None = None,
        entry_points: Iterable[EntryPoint] | None = None,
    ) -> None:
        self.group = group
        self._what = what
        self._builtins = dict(builtins or {})
        self._plugins: dict[str, list[EntryPoint]] = {}
        found = entry_points if entry_points is not None else _group(group)
        for entry_point in found:
            if entry_point.name.startswith(BUILTIN_PREFIX):
                continue  # reserved: ignored
            registered = self._plugins.setdefault(entry_point.name, [])
            known = {_distribution(other) for other in registered} - {UNKNOWN_DISTRIBUTION}
            if _distribution(entry_point) not in known:
                registered.append(entry_point)
        self._loaded: dict[str, P | PluginKindLoadError] = {}

    def kinds(self) -> list[str]:
        return sorted(self._builtins.keys() | self._plugins.keys())

    def get(self, kind: str) -> P:
        """The plugin of `kind`; raises a `PluginKindError` when it cannot be used."""
        if kind in self._builtins:
            return self._builtins[kind]
        registered = self._plugins.get(kind)
        if not registered:
            matches = get_close_matches(kind, self.kinds(), n=1)
            raise UnknownPluginKindError(self._what, kind, matches[0] if matches else None)
        if len(registered) > 1:
            raise PluginKindConflictError(self._what, kind, map(_distribution, registered))
        loaded = self._loaded.get(kind)
        if loaded is None:
            loaded = self._load(kind, registered[0])
            self._loaded[kind] = loaded
        if isinstance(loaded, PluginKindLoadError):
            raise loaded
        return loaded

    def _load(self, kind: str, entry_point: EntryPoint) -> P | PluginKindLoadError:
        try:
            obj: object = entry_point.load()
        except Exception as exc:
            reason = f"{entry_point.value}: {type(exc).__name__}: {exc}"
            return PluginKindLoadError(self._what, kind, reason)
        problem = _shape_problem(obj)
        if problem is not None:
            reason = f"{entry_point.value} is not a {self._what} plugin: {problem}"
            return PluginKindLoadError(self._what, kind, reason)
        return cast("P", obj)


def _group(group: str) -> Iterable[EntryPoint]:
    return entry_points(group=group)
