"""`builtin.json_schema`: the selected value is valid by a JSON Schema 2020-12 (design D7).

The schema is checked once, in `build`. Remote `$ref`s are never fetched: the registry refuses
every retrieval, so an unresolvable reference is a scoring error of the pair, not a request.
`format` is an annotation in draft 2020-12 and is not checked.
"""

from pathlib import Path
from typing import Any, Self

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError
from pydantic import BaseModel, Field, JsonValue, model_validator
from referencing import Registry, Resource
from referencing.exceptions import NoSuchResource

from magistrate.datasets._json import StrictJsonError, loads_strict
from magistrate.datasets._paths import PathRuleError, resolve_inside
from magistrate.datasets._yaml import YamlDocument, YamlError, compose
from magistrate.metrics.base import BuildContext, MetricParamError, Sample, Scorer, ScoreValue
from magistrate.metrics.builtin._common import BuiltinMetric, FunctionScorer, OutputParams
from magistrate.metrics.paths import Missing

__all__ = ["JSON_SCHEMA"]

_SCHEMA_SUFFIXES = {".json": "json", ".yaml": "yaml", ".yml": "yaml"}


class JsonSchemaParams(OutputParams):
    # `schema` would shadow a (deprecated) `BaseModel` method: the field is aliased.
    inline_schema: JsonValue = Field(default=None, alias="schema")
    schema_file: str | None = None
    parse_json: bool = False

    @model_validator(mode="after")
    def _one_schema(self) -> Self:
        inline = "inline_schema" in self.model_fields_set
        if inline == (self.schema_file is not None):
            msg = "exactly one of `schema` and `schema_file` is required"
            raise ValueError(msg)
        return self


def _no_retrieval(uri: str) -> Resource[Any]:
    raise NoSuchResource(uri)


_OFFLINE: Registry[Any] = Registry(retrieve=_no_retrieval)  # type: ignore[call-arg]


def _read_schema_file(root: Path, raw: str) -> JsonValue:
    try:
        path, _ = resolve_inside(root, raw)
    except PathRuleError as exc:
        raise MetricParamError("schema_file", str(exc)) from None
    syntax = _SCHEMA_SUFFIXES.get(path.suffix.lower())
    if syntax is None:
        raise MetricParamError("schema_file", f"must be a .json, .yaml or .yml file: {raw!r}")
    try:
        text = path.read_text(encoding="utf-8").removeprefix("﻿")
    except (OSError, UnicodeDecodeError) as exc:
        raise MetricParamError("schema_file", f"cannot read {raw!r}: {exc}") from None
    try:
        if syntax == "json":
            return loads_strict(text)
        document = compose(text)
        return YamlDocument.construct(document.root) if document.root is not None else None
    except (StrictJsonError, YamlError) as exc:
        raise MetricParamError("schema_file", f"{raw!r}: {exc}") from None


def _json_schema(params: BaseModel | None, context: BuildContext) -> Scorer:
    assert isinstance(params, JsonSchemaParams)
    if params.schema_file is not None:
        param, schema = "schema_file", _read_schema_file(context.root, params.schema_file)
    else:
        param, schema = "schema", params.inline_schema
    if not isinstance(schema, dict | bool):
        raise MetricParamError(param, "invalid JSON Schema: must be an object or a boolean")
    try:
        Draft202012Validator.check_schema(schema)
    except SchemaError as exc:
        raise MetricParamError(param, f"invalid JSON Schema: {exc.message}") from None
    validator = Draft202012Validator(schema, registry=_OFFLINE)

    def score(sample: Sample) -> ScoreValue:
        value = params.selected(sample)
        if isinstance(value, Missing):
            return 0.0
        if params.parse_json and isinstance(value, str):
            try:
                value = loads_strict(value)
            except StrictJsonError:
                return 0.0
        return validator.is_valid(value)

    return FunctionScorer(score)


JSON_SCHEMA = BuiltinMetric(
    frozenset({"binary"}), "binary", "higher_is_better", JsonSchemaParams, _json_schema
)
