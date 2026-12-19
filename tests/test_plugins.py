"""The generic entry point registry (trace-resolver-and-run-import D3)."""

from importlib.metadata import EntryPoint

import pytest

from magistrate.plugins import (
    EntryPointRegistry,
    PluginKindConflictError,
    PluginKindLoadError,
    UnknownPluginKindError,
)
from tests import trace_plugins

GROUP = "magistrate.trace_resolvers"
MODULE = "tests.trace_plugins"


def ep(name: str, value: str) -> EntryPoint:
    return EntryPoint(name=name, value=value, group=GROUP)


def test_builtins_and_plugins_are_listed_and_loaded() -> None:
    registry = EntryPointRegistry[object](
        GROUP,
        "trace resolver",
        builtins={"builtin.x": 1},
        entry_points=[ep("acme.plugin", f"{MODULE}:plugin")],
    )

    assert registry.kinds() == ["acme.plugin", "builtin.x"]
    assert registry.get("builtin.x") == 1
    assert registry.get("acme.plugin") is trace_plugins.plugin


def test_unknown_kind_suggests_the_closest() -> None:
    registry = EntryPointRegistry[object](
        GROUP, "trace resolver", entry_points=[ep("example.chronicle", f"{MODULE}:plugin")]
    )

    with pytest.raises(UnknownPluginKindError, match=r"did you mean 'example\.chronicle'") as info:
        registry.get("example.chronicl")

    assert info.value.kind == "example.chronicl"
    with pytest.raises(UnknownPluginKindError) as nothing:
        registry.get("zzz")
    assert "did you mean" not in str(nothing.value)


def test_two_registrations_conflict() -> None:
    registry = EntryPointRegistry[object](
        GROUP,
        "trace resolver",
        entry_points=[ep("acme.x", f"{MODULE}:plugin"), ep("acme.x", f"{MODULE}:exploding")],
    )

    with pytest.raises(PluginKindConflictError, match=r"acme\.x"):
        registry.get("acme.x")


def test_failed_import_is_a_load_error_and_is_remembered() -> None:
    registry = EntryPointRegistry[object](
        GROUP, "trace resolver", entry_points=[ep("acme.bad", "tests.nope_module:plugin")]
    )

    with pytest.raises(PluginKindLoadError, match=r"acme\.bad.*ModuleNotFoundError"):
        registry.get("acme.bad")
    with pytest.raises(PluginKindLoadError):
        registry.get("acme.bad")


def test_a_class_is_not_a_plugin() -> None:
    registry = EntryPointRegistry[object](
        GROUP, "trace resolver", entry_points=[ep("acme.cls", f"{MODULE}:AsClass")]
    )

    with pytest.raises(PluginKindLoadError, match="is a class; register an instance"):
        registry.get("acme.cls")


def test_an_object_without_build_is_not_a_plugin() -> None:
    registry = EntryPointRegistry[object](
        GROUP, "trace resolver", entry_points=[ep("acme.no", f"{MODULE}:not_a_plugin")]
    )

    with pytest.raises(PluginKindLoadError, match="`build` must be callable"):
        registry.get("acme.no")


def test_builtin_prefix_is_reserved() -> None:
    registry = EntryPointRegistry[object](
        GROUP, "trace resolver", entry_points=[ep("builtin.directory", f"{MODULE}:plugin")]
    )

    assert registry.kinds() == []


def test_a_broken_plugin_nobody_uses_does_not_matter() -> None:
    registry = EntryPointRegistry[object](
        GROUP,
        "trace resolver",
        builtins={"builtin.x": 1},
        entry_points=[ep("acme.bad", "tests.nope_module:plugin")],
    )

    assert registry.get("builtin.x") == 1
