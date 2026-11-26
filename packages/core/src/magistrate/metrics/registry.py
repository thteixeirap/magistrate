"""Where metric kinds come from: built-ins in code, plugins by entry points (design D3).

Built-in metrics live in a table in `magistrate.metrics.builtin`, so the `builtin.` prefix is
reserved by construction and they work without installed metadata. Plugins are the entry points
of the `magistrate.metrics` group, named after their `kind`. An entry point is loaded only when
its `kind` is asked for: a broken plugin, or a `kind` registered by two distributions, only
fails the suites that use it.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from importlib.metadata import EntryPoint, entry_points
from typing import cast, get_args

from pydantic import BaseModel

from magistrate.metrics.base import MetricPlugin
from magistrate_contracts import Direction, MetricType

__all__ = [
    "BUILTIN_DISTRIBUTION",
    "BUILTIN_PREFIX",
    "ENTRY_POINT_GROUP",
    "JUDGE_KIND",
    "KindConflictError",
    "KindInfo",
    "MetricRegistry",
    "PluginLoadError",
    "RegistryError",
    "UnknownKindError",
]

ENTRY_POINT_GROUP = "magistrate.metrics"
BUILTIN_PREFIX = "builtin."
BUILTIN_DISTRIBUTION = "magistrate"
JUDGE_KIND = "builtin.judge"
UNKNOWN_DISTRIBUTION = "?"

_TYPES = frozenset(get_args(MetricType))
_DIRECTIONS = frozenset(get_args(Direction))


class RegistryError(Exception):
    """A `kind` that cannot be used. The message names the `kind`."""


class UnknownKindError(RegistryError):
    def __init__(self, kind: str, suggestion: str | None = None) -> None:
        hint = f"; did you mean {suggestion!r}?" if suggestion else ""
        super().__init__(f"unknown metric kind {kind!r}{hint}")
        self.kind = kind


class KindConflictError(RegistryError):
    def __init__(self, kind: str, distributions: Iterable[str]) -> None:
        names = ", ".join(sorted(distributions))
        super().__init__(f"metric kind {kind!r} is registered by more than one package: {names}")
        self.kind = kind


class PluginLoadError(RegistryError):
    def __init__(self, kind: str, reason: str, status: str) -> None:
        super().__init__(f"cannot load metric kind {kind!r}: {reason}")
        self.kind = kind
        self.status = status
        """Short form for listings: `load_error: ImportError`."""


@dataclass(frozen=True, slots=True)
class KindInfo:
    """One row of `magistrate metrics list`."""

    kind: str
    distribution: str
    status: str
    """`ok`, `load_error: <ExceptionType>` or `conflict: <reason>`."""
    types: tuple[MetricType, ...] = ()
    default_type: MetricType | None = None
    default_direction: Direction | None = None


def _distribution(entry_point: EntryPoint) -> str:
    dist = entry_point.dist
    return dist.name if dist is not None else UNKNOWN_DISTRIBUTION


def _shape_problem(obj: object) -> str | None:
    """Why `obj` does not satisfy `MetricPlugin`, or `None` when it does."""
    if isinstance(obj, type):
        return "is a class; register an instance"
    types = getattr(obj, "types", None)
    if not isinstance(types, frozenset | set) or not types or not types <= _TYPES:
        return "`types` must be a non-empty set of metric types"
    if getattr(obj, "default_type", None) not in types:
        return "`default_type` must be one of `types`"
    if getattr(obj, "default_direction", None) not in _DIRECTIONS:
        return "`default_direction` must be higher_is_better or lower_is_better"
    params = getattr(obj, "params", None)
    if params is not None and not (isinstance(params, type) and issubclass(params, BaseModel)):
        return "`params` must be a pydantic model class or None"
    if not callable(getattr(obj, "build", None)):
        return "`build` must be callable"
    return None


def _default_entry_points() -> Iterable[EntryPoint]:
    return entry_points(group=ENTRY_POINT_GROUP)


def _builtins() -> Mapping[str, MetricPlugin]:
    from magistrate.judge.metric import JUDGE
    from magistrate.metrics.builtin import BUILTINS

    # The judge lives in its own package (llm-judge D1); importing it from the table module
    # would be an import cycle (`judge.params` uses the table's parameter models).
    return {**BUILTINS, JUDGE_KIND: JUDGE}


class MetricRegistry:
    """Built-in metrics plus the plugins of an entry point group, loaded on demand."""

    def __init__(
        self,
        entry_points: Iterable[EntryPoint] | None = None,
        *,
        builtins: Mapping[str, MetricPlugin] | None = None,
    ) -> None:
        self._builtins = dict(_builtins() if builtins is None else builtins)
        self._plugins: dict[str, list[EntryPoint]] = {}
        self._reserved: list[EntryPoint] = []
        for entry_point in _default_entry_points() if entry_points is None else entry_points:
            if entry_point.name.startswith(BUILTIN_PREFIX):
                self._reserved.append(entry_point)
                continue
            registered = self._plugins.setdefault(entry_point.name, [])
            distribution = _distribution(entry_point)
            # The same distribution seen twice (e.g. on two paths) is not a conflict; two
            # entry points of unknown origin are, since nothing says they are the same.
            known = {_distribution(other) for other in registered} - {UNKNOWN_DISTRIBUTION}
            if distribution not in known:
                registered.append(entry_point)
        self._loaded: dict[str, MetricPlugin | PluginLoadError] = {}

    def kinds(self) -> list[str]:
        """Every usable or broken `kind`, sorted, without loading any plugin."""
        return sorted(self._builtins.keys() | self._plugins.keys())

    def get(self, kind: str) -> MetricPlugin:
        """The plugin of `kind`; raises a `RegistryError` subclass when it cannot be used."""
        if kind in self._builtins:
            return self._builtins[kind]
        registered = self._plugins.get(kind)
        if not registered:
            raise UnknownKindError(kind, self._suggestion(kind))
        if len(registered) > 1:
            raise KindConflictError(kind, map(_distribution, registered))
        loaded = self._loaded.get(kind)
        if loaded is None:
            loaded = self._load(kind, registered[0])
            self._loaded[kind] = loaded
        if isinstance(loaded, PluginLoadError):
            raise loaded
        return loaded

    def describe(self) -> list[KindInfo]:
        """One row per registration, loading every plugin, sorted by `kind`."""
        rows = [
            self._info(kind, plugin, BUILTIN_DISTRIBUTION)
            for kind, plugin in self._builtins.items()
        ]
        for kind, registered in self._plugins.items():
            if len(registered) > 1:
                others = {_distribution(ep) for ep in registered}
                for entry_point in registered:
                    names = ", ".join(sorted(others - {_distribution(entry_point)})) or "?"
                    rows.append(
                        KindInfo(
                            kind,
                            _distribution(entry_point),
                            f"conflict: also registered by {names}",
                        )
                    )
                continue
            try:
                plugin = self.get(kind)
            except PluginLoadError as exc:
                rows.append(KindInfo(kind, _distribution(registered[0]), exc.status))
                continue
            rows.append(self._info(kind, plugin, _distribution(registered[0])))
        rows.extend(
            KindInfo(ep.name, _distribution(ep), "conflict: the builtin. prefix is reserved")
            for ep in self._reserved
        )
        return sorted(rows, key=lambda row: (row.kind, row.distribution != BUILTIN_DISTRIBUTION))

    @staticmethod
    def _info(kind: str, plugin: MetricPlugin, distribution: str) -> KindInfo:
        return KindInfo(
            kind=kind,
            distribution=distribution,
            status="ok",
            types=tuple(sorted(plugin.types)),
            default_type=plugin.default_type,
            default_direction=plugin.default_direction,
        )

    @staticmethod
    def _load(kind: str, entry_point: EntryPoint) -> MetricPlugin | PluginLoadError:
        try:
            obj: object = entry_point.load()
        except Exception as exc:
            name = type(exc).__name__
            return PluginLoadError(
                kind, f"{entry_point.value}: {name}: {exc}", f"load_error: {name}"
            )
        problem = _shape_problem(obj)
        if problem is not None:
            reason = f"{entry_point.value} is not a metric plugin: {problem}"
            return PluginLoadError(kind, reason, "load_error: not a metric plugin")
        return cast("MetricPlugin", obj)

    def _suggestion(self, kind: str) -> str | None:
        from difflib import get_close_matches

        matches = get_close_matches(kind, self.kinds(), n=1)
        return matches[0] if matches else None
