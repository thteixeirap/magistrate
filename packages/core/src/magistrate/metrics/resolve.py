"""Resolving the metrics of a suite before the first case (design D4).

Every metric is checked and every problem collected, so one `magistrate run` lists them all:
unknown, broken or conflicting `kind`, a `type` the `kind` does not accept, invalid parameters,
and parameters `build` cannot use. Problems are loader `Issue`s, printed like the ones of
`magistrate dataset validate`.
"""

from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, ValidationError

from magistrate.datasets.errors import Issue
from magistrate.metrics.base import (
    BuildContext,
    MetricParamError,
    MetricPlugin,
    Scorer,
    TrajectoryLookup,
)
from magistrate.metrics.registry import MetricRegistry, RegistryError
from magistrate_contracts import JudgeDefinition, MetricConfig, MetricDefinition, SuiteConfig

__all__ = ["MetricConfigError", "ResolvedMetric", "resolve_metrics"]


@dataclass(frozen=True, slots=True)
class ResolvedMetric:
    """A metric ready to score: its name, its definition for `run.json` and its scorer."""

    name: str
    definition: MetricDefinition
    scorer: Scorer


class MetricConfigError(Exception):
    """Some metrics of the suite cannot be used. `issues` holds every problem found."""

    def __init__(self, issues: Iterable[Issue], built: Sequence[ResolvedMetric] = ()) -> None:
        self.issues = tuple(issues)
        self.built = tuple(built)
        """Metrics that did resolve: the caller closes their scorers (`close_scorers`)."""
        if not self.issues:
            msg = "MetricConfigError needs at least one issue"
            raise ValueError(msg)
        super().__init__(str(self))

    def __str__(self) -> str:
        count = len(self.issues)
        header = "1 problem found" if count == 1 else f"{count} problems found"
        return "\n".join([header, *(f"  {issue}" for issue in self.issues)])


@dataclass(frozen=True, slots=True)
class _Problems:
    file: Path
    index: int
    name: str
    found: list[Issue]

    def add(self, param: str | None, message: str) -> None:
        field = f"metrics[{self.index}]" + (f".{param}" if param else "")
        self.found.append(
            Issue(file=self.file, field=field, message=f"metric {self.name!r}: {message}")
        )


def _validation_message(error: dict[str, object]) -> str:
    match error["type"]:
        case "extra_forbidden":
            return "unknown parameter"
        case "missing":
            return "missing required parameter"
        case _:
            return str(error["msg"]).removeprefix("Value error, ")


def _accepted_names(model: type[BaseModel]) -> set[str]:
    """The parameter names `model` reads: each field's alias, and its name when allowed."""
    by_name = bool(
        model.model_config.get("populate_by_name") or model.model_config.get("validate_by_name")
    )
    names = set()
    for name, field in model.model_fields.items():
        names.add(field.alias or name)
        if field.alias is None or by_name:
            names.add(name)
    return names


def _params(metric: MetricConfig, plugin: MetricPlugin, problems: _Problems) -> BaseModel | None:
    """The validated parameters; `None` with problems added when they are invalid.

    Unknown parameters are rejected here, whatever the `extra` setting of the plugin's model:
    a typo must never be silently ignored (spec "Validação das métricas da suíte").
    """
    extra = dict(metric.model_extra or {})
    if plugin.params is None:
        for key in extra:
            problems.add(key, f"unknown parameter ({metric.kind} takes no parameters)")
        return None
    accepted = _accepted_names(plugin.params)
    found: list[tuple[str | None, str]] = [
        (key, "unknown parameter") for key in extra if key not in accepted
    ]
    params: BaseModel | None = None
    try:
        params = plugin.params.model_validate({k: v for k, v in extra.items() if k in accepted})
    except ValidationError as exc:
        for error in exc.errors(include_url=False):
            param = ".".join(str(part) for part in error["loc"]) or None
            found.append((param, _validation_message(dict(error))))
    # In the order the parameters appear in the config; model-level problems last.
    order = {key: index for index, key in enumerate(extra)}
    found.sort(key=lambda item: order.get((item[0] or "").split(".")[0], len(order)))
    for param, message in found:
        problems.add(param, message)
    return None if found else params


def _resolve_one(
    metric: MetricConfig,
    problems: _Problems,
    registry: MetricRegistry,
    root: Path,
    environ: Mapping[str, str] | None,
    trace_resolver: TrajectoryLookup | None,
) -> ResolvedMetric | None:
    try:
        plugin = registry.get(metric.kind)
    except RegistryError as exc:
        problems.add("kind", str(exc))
        return None
    before = len(problems.found)
    if metric.type is not None and metric.type not in plugin.types:
        accepted = ", ".join(sorted(plugin.types))
        problems.add(
            "type",
            f"type {metric.type!r} is not accepted by {metric.kind} (accepted: {accepted})",
        )
    params = _params(metric, plugin, problems)
    if len(problems.found) > before:
        return None
    try:
        context = BuildContext(
            root=root,
            name=metric.name,
            metric_type=metric.type or plugin.default_type,
            environ=environ,
            trace_resolver=trace_resolver,
        )
        scorer = plugin.build(params, context)
    except MetricParamError as exc:
        problems.add(exc.param, exc.message)
        return None
    except Exception as exc:
        problems.add(None, f"{metric.kind} failed to build: {type(exc).__name__}: {exc}")
        return None
    # A scorer that is an LLM judge says which one (llm-judge D13); `None` for the others.
    judge = getattr(scorer, "judge_definition", None)
    definition = MetricDefinition(
        kind=metric.kind,
        type=metric.type or plugin.default_type,
        direction=metric.direction or plugin.default_direction,
        critical=metric.critical,
        judge=judge if isinstance(judge, JudgeDefinition) else None,
    )
    return ResolvedMetric(name=metric.name, definition=definition, scorer=scorer)


def resolve_metrics(
    config: SuiteConfig,
    *,
    config_path: Path,
    root: Path,
    registry: MetricRegistry | None = None,
    environ: Mapping[str, str] | None = None,
    only: Collection[str] | None = None,
    trace_resolvers: TrajectoryLookup | None = None,
    extra_issues: Sequence[Issue] = (),
) -> tuple[ResolvedMetric, ...]:
    """Every metric of `config`, in config order; raises `MetricConfigError` with all problems.

    `only` restricts resolution to the metrics with those names; problems keep the index of the
    metric in the whole config.

    `root` is the config directory (where `schema_file` is read from); `config_path` only
    locates the problems.

    `trace_resolvers` reaches the scorers through `BuildContext.trace_resolver`. `extra_issues`
    (the problems of building the resolvers) are listed first, with the metric problems, in the
    same `MetricConfigError`.
    """
    registry = registry if registry is not None else MetricRegistry()
    found: list[Issue] = list(extra_issues)
    resolved = []
    for index, metric in enumerate(config.metrics):
        if only is not None and metric.name not in only:
            continue
        problems = _Problems(config_path, index, metric.name, found)
        result = _resolve_one(metric, problems, registry, root, environ, trace_resolvers)
        if result is not None:
            resolved.append(result)
    if found:
        raise MetricConfigError(found, built=resolved)
    return tuple(resolved)
