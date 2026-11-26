"""Registry of metric kinds: built-ins and entry points (design D3, spec "Métricas externas")."""

from importlib.metadata import EntryPoint

import pytest

from magistrate.metrics.builtin import BUILTINS
from magistrate.metrics.registry import (
    JUDGE_KIND,
    KindConflictError,
    MetricRegistry,
    PluginLoadError,
    UnknownKindError,
)
from tests.metrics import plugins
from tests.metrics.helpers import entry_point, resolve

PLUGINS = "tests.metrics.plugins"


def test_builtins_need_no_metadata() -> None:
    registry = MetricRegistry([])

    assert registry.kinds() == sorted({*BUILTINS, JUDGE_KIND})
    assert registry.get("builtin.exact_match") is BUILTINS["builtin.exact_match"]


def test_installed_plugin_is_loaded() -> None:
    registry = MetricRegistry([entry_point("acme.no_pii", f"{PLUGINS}:no_pii", "acme-metrics")])

    assert registry.get("acme.no_pii") is plugins.no_pii
    assert "acme.no_pii" in registry.kinds()


def test_broken_plugin_not_used_does_not_matter() -> None:
    registry = MetricRegistry(
        [entry_point("acme.broken", "tests.metrics.broken_plugin:metric", "acme-metrics")]
    )

    [resolved] = resolve({"name": "exact", "kind": "builtin.exact_match"}, registry=registry)

    assert resolved.name == "exact"
    assert "acme.broken" in registry.kinds()


def test_broken_plugin_used_is_a_load_error() -> None:
    registry = MetricRegistry(
        [entry_point("acme.broken", "tests.metrics.broken_plugin:metric", "acme-metrics")]
    )

    with pytest.raises(
        PluginLoadError, match="ImportError: missing optional dependency"
    ) as excinfo:
        registry.get("acme.broken")

    assert excinfo.value.status == "load_error: ImportError"
    with pytest.raises(PluginLoadError):  # cached, not imported again
        registry.get("acme.broken")


def test_plugins_are_loaded_only_when_used(monkeypatch: pytest.MonkeyPatch) -> None:
    loaded: list[str] = []
    ep = entry_point("acme.no_pii", f"{PLUGINS}:no_pii", "acme-metrics")
    registry = MetricRegistry([ep])

    def load(self: EntryPoint) -> object:
        loaded.append(self.name)
        return plugins.no_pii

    monkeypatch.setattr(EntryPoint, "load", load)

    registry.kinds()
    assert loaded == []
    registry.get("acme.no_pii")
    registry.get("acme.no_pii")
    assert loaded == ["acme.no_pii"]


def test_kind_registered_twice() -> None:
    registry = MetricRegistry(
        [
            entry_point("acme.no_pii", f"{PLUGINS}:no_pii", "acme-metrics"),
            entry_point("acme.no_pii", f"{PLUGINS}:no_pii", "other-metrics"),
        ]
    )

    with pytest.raises(KindConflictError, match=r"acme\.no_pii") as excinfo:
        registry.get("acme.no_pii")

    assert "acme-metrics, other-metrics" in str(excinfo.value)


def test_same_distribution_twice_is_not_a_conflict() -> None:
    ep = entry_point("acme.no_pii", f"{PLUGINS}:no_pii", "acme-metrics")

    assert MetricRegistry([ep, ep]).get("acme.no_pii") is plugins.no_pii


def test_unknown_distributions_with_the_same_kind_conflict() -> None:
    registry = MetricRegistry(
        [entry_point("acme.x", f"{PLUGINS}:no_pii"), entry_point("acme.x", f"{PLUGINS}:picky")]
    )

    with pytest.raises(KindConflictError, match=r"\?, \?"):
        registry.get("acme.x")


def test_reserved_prefix() -> None:
    registry = MetricRegistry(
        [entry_point("builtin.exact_match", f"{PLUGINS}:no_pii", "acme-metrics")]
    )

    assert registry.get("builtin.exact_match") is BUILTINS["builtin.exact_match"]
    rows = [row for row in registry.describe() if row.kind == "builtin.exact_match"]
    assert [(row.distribution, row.status) for row in rows] == [
        ("magistrate", "ok"),
        ("acme-metrics", "conflict: the builtin. prefix is reserved"),
    ]


def test_reserved_prefix_without_a_builtin_is_still_reserved() -> None:
    registry = MetricRegistry([entry_point("builtin.tool_match", f"{PLUGINS}:no_pii", "acme")])

    with pytest.raises(UnknownKindError):
        registry.get("builtin.tool_match")


def test_unknown_kind_suggests_a_close_one() -> None:
    with pytest.raises(UnknownKindError, match=r"did you mean 'builtin\.exact_match'"):
        MetricRegistry([]).get("builtin.exact_macth")


def test_unknown_kind_without_suggestion() -> None:
    with pytest.raises(UnknownKindError) as excinfo:
        MetricRegistry([]).get("zzz")

    assert str(excinfo.value) == "unknown metric kind 'zzz'"


@pytest.mark.parametrize(
    ("attribute", "problem"),
    [
        ("not_a_plugin", "`types` must be"),
        ("bad_types", "`types` must be"),
        ("Threshold", "is a class"),
    ],
)
def test_object_that_is_not_a_plugin(attribute: str, problem: str) -> None:
    registry = MetricRegistry([entry_point("acme.x", f"{PLUGINS}:{attribute}", "acme")])

    with pytest.raises(PluginLoadError, match="is not a metric plugin") as excinfo:
        registry.get("acme.x")

    assert problem in str(excinfo.value)
    assert excinfo.value.status == "load_error: not a metric plugin"


def test_shape_checks() -> None:
    from magistrate.metrics.registry import _shape_problem

    class Shape:
        types = frozenset({"binary"})
        default_type = "binary"
        default_direction = "higher_is_better"
        params = None

        def build(self) -> None: ...

    good = Shape()
    assert _shape_problem(good) is None
    for attribute, value, problem in [
        ("default_type", "ordinal", "`default_type`"),
        ("default_direction", "up", "`default_direction`"),
        ("params", dict, "`params`"),
        ("build", None, "`build`"),
    ]:
        bad = Shape()
        setattr(bad, attribute, value)
        assert problem in (_shape_problem(bad) or ""), attribute


def test_describe_lists_everything_sorted() -> None:
    registry = MetricRegistry(
        [
            entry_point("acme.no_pii", f"{PLUGINS}:no_pii", "acme-metrics"),
            entry_point("acme.broken", "tests.metrics.broken_plugin:metric", "acme-metrics"),
            entry_point("acme.twice", f"{PLUGINS}:no_pii", "one"),
            entry_point("acme.twice", f"{PLUGINS}:no_pii", "two"),
        ]
    )

    rows = registry.describe()

    assert [row.kind for row in rows] == sorted(row.kind for row in rows)
    by_kind = {(row.kind, row.distribution): row for row in rows}
    assert by_kind["acme.no_pii", "acme-metrics"].status == "ok"
    assert by_kind["acme.no_pii", "acme-metrics"].types == ("binary",)
    assert by_kind["acme.broken", "acme-metrics"].status == "load_error: ImportError"
    assert by_kind["acme.twice", "one"].status == "conflict: also registered by two"
    assert by_kind["acme.twice", "two"].status == "conflict: also registered by one"
    builtin = by_kind["builtin.field", "magistrate"]
    assert builtin.types == ("binary", "continuous", "ordinal")
    assert builtin.default_type == "continuous"
    assert builtin.default_direction == "higher_is_better"


def test_default_entry_points_come_from_the_environment() -> None:
    assert set(BUILTINS) <= set(MetricRegistry().kinds())
