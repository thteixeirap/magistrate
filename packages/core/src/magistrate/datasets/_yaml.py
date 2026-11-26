"""Strict YAML on top of PyYAML (design D4).

PyYAML implements YAML 1.1, where `no` is `False`, `2026-11-25` is a date and a repeated key
silently wins. Datasets and configs are written by people and must mean exactly one thing, so
the loader here accepts only JSON values with the YAML 1.2 core schema rules:

- booleans are only `true`/`false` (any case); `yes`, `no`, `on`, `off`, `y` and `n` are strings;
- no timestamps, no merge keys (`<<`), no sexagesimal or leading-zero octal integers;
- `.nan` and `.inf` (and floats that overflow to infinity) are errors;
- keys are strings and appear once per mapping;
- explicit tags (`!!str`, `!!binary`, `!foo`), anchors and aliases are errors;
- a file holds at most one document.

Composition (syntax) errors are fatal for the whole file. Construction errors are raised per
node, so a caller can construct the items of a top-level list one by one and report each.
"""

import math
import re
from dataclasses import dataclass
from typing import Any, cast

import yaml
from pydantic import JsonValue
from yaml.constructor import ConstructorError
from yaml.events import AliasEvent, CollectionStartEvent, Event, ScalarEvent
from yaml.nodes import MappingNode, Node, ScalarNode, SequenceNode

__all__ = ["YamlDocument", "YamlError", "compose"]

_REJECTED = "_magistrate_rejected"
_NON_FINITE_TAG = "tag:magistrate,2026:non-finite"


class YamlError(ValueError):
    """Invalid YAML for a dataset or config. `line` is 1-based when known."""

    def __init__(self, message: str, line: int | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.line = line


class StrictLoader(yaml.SafeLoader):
    """A `SafeLoader` restricted to unambiguous JSON values."""

    def compose_node(self, parent: Node | None, index: int) -> Node | None:
        event = cast("Event | None", self.peek_event())  # type: ignore[no-untyped-call]
        if isinstance(event, AliasEvent):
            msg = "anchors and aliases are not supported; repeat the value instead"
            mark = event.start_mark
            raise YamlError(msg, line=mark.line + 1 if mark is not None else None)
        problem: str | None = None
        if isinstance(event, ScalarEvent | CollectionStartEvent):
            if event.anchor is not None:
                problem = "anchors and aliases are not supported; repeat the value instead"
            elif event.tag is not None:
                problem = f"explicit tags are not supported (found {event.tag!r})"
        node = super().compose_node(parent, index)
        if problem is not None and node is not None:
            setattr(node, _REJECTED, problem)
        return node

    def construct_object(self, node: Node, deep: bool = False) -> Any:  # noqa: ANN401
        problem = getattr(node, _REJECTED, None)
        if problem is not None:
            raise ConstructorError(None, None, problem, node.start_mark)
        return super().construct_object(node, deep=True)


# Start from empty tables: PyYAML copies the base class tables on the first `add_*` call
# unless the subclass already owns one, and the SafeLoader ones are exactly what is replaced.
StrictLoader.yaml_implicit_resolvers = {}
StrictLoader.yaml_constructors = {}


def _add_resolver(tag: str, pattern: str) -> None:
    StrictLoader.add_implicit_resolver(tag, re.compile(pattern), None)


# Order matters: the first matching resolver wins, and every plain scalar not matched is a string.
_add_resolver("tag:yaml.org,2002:null", r"^(?:~|null|Null|NULL|)$")
_add_resolver("tag:yaml.org,2002:bool", r"^(?:true|True|TRUE|false|False|FALSE)$")
_add_resolver("tag:yaml.org,2002:int", r"^(?:[-+]?[0-9]+|0o[0-7]+|0x[0-9a-fA-F]+)$")
_add_resolver(
    "tag:yaml.org,2002:float",
    r"^[-+]?(?:\.[0-9]+|[0-9]+(?:\.[0-9]*)?)(?:[eE][-+]?[0-9]+)?$",
)
_add_resolver(_NON_FINITE_TAG, r"^(?:[-+]?\.(?:inf|Inf|INF)|\.(?:nan|NaN|NAN))$")


def _scalar(loader: StrictLoader, node: Node) -> str:
    return loader.construct_scalar(cast("ScalarNode", node))


def _construct_null(loader: StrictLoader, node: Node) -> None:
    return None


def _construct_bool(loader: StrictLoader, node: Node) -> bool:
    return _scalar(loader, node).lower() == "true"


def _construct_int(loader: StrictLoader, node: Node) -> int:
    value = _scalar(loader, node)
    if value.startswith("0o"):
        return int(value[2:], 8)
    if value.startswith("0x"):
        return int(value[2:], 16)
    return int(value, 10)


def _construct_float(loader: StrictLoader, node: Node) -> float:
    value = float(_scalar(loader, node))
    if not math.isfinite(value):
        raise ConstructorError(None, None, "number is too large to be finite", node.start_mark)
    return value


def _construct_non_finite(loader: StrictLoader, node: Node) -> float:
    raise ConstructorError(
        None, None, f"{_scalar(loader, node)!r} is not a finite number", node.start_mark
    )


def _construct_str(loader: StrictLoader, node: Node) -> str:
    return _scalar(loader, node)


def _construct_seq(loader: StrictLoader, node: Node) -> list[JsonValue]:
    assert isinstance(node, SequenceNode)
    return [loader.construct_object(child) for child in node.value]


def _construct_map(loader: StrictLoader, node: Node) -> dict[str, JsonValue]:
    assert isinstance(node, MappingNode)
    result: dict[str, JsonValue] = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node)
        if not isinstance(key, str):
            raise ConstructorError(
                None, None, f"keys must be strings (found {key!r}); quote it", key_node.start_mark
            )
        if key in result:
            raise ConstructorError(None, None, f"duplicate key {key!r}", key_node.start_mark)
        result[key] = loader.construct_object(value_node)
    return result


def _construct_undefined(loader: StrictLoader, node: Node) -> None:
    raise ConstructorError(None, None, f"unsupported YAML type {node.tag!r}", node.start_mark)


for _tag, _constructor in {
    "tag:yaml.org,2002:null": _construct_null,
    "tag:yaml.org,2002:bool": _construct_bool,
    "tag:yaml.org,2002:int": _construct_int,
    "tag:yaml.org,2002:float": _construct_float,
    "tag:yaml.org,2002:str": _construct_str,
    "tag:yaml.org,2002:seq": _construct_seq,
    "tag:yaml.org,2002:map": _construct_map,
    _NON_FINITE_TAG: _construct_non_finite,
    None: _construct_undefined,
}.items():
    StrictLoader.add_constructor(_tag, _constructor)


def _error(exc: yaml.MarkedYAMLError) -> YamlError:
    mark = exc.problem_mark or exc.context_mark
    message = " ".join(part for part in (exc.context, exc.problem) if part) or "invalid YAML"
    return YamlError(message, line=mark.line + 1 if mark is not None else None)


@dataclass(frozen=True, slots=True)
class YamlDocument:
    """A composed (syntactically valid) YAML document, constructed on demand."""

    root: Node | None

    @property
    def items(self) -> list[Node] | None:
        """The nodes of a top-level list, or `None` when the root is not a list."""
        return list(self.root.value) if isinstance(self.root, SequenceNode) else None

    @staticmethod
    def line_of(node: Node) -> int:
        return int(node.start_mark.line) + 1

    @staticmethod
    def construct(node: Node) -> JsonValue:
        """Build the JSON value of a node, raising `YamlError` at the first invalid value."""
        loader = StrictLoader("")
        try:
            return cast("JsonValue", loader.construct_document(node))
        except yaml.MarkedYAMLError as exc:
            raise _error(exc) from None
        finally:
            loader.dispose()


def compose(text: str) -> YamlDocument:
    """Parse the syntax of a single-document YAML text; raises `YamlError`."""
    loader = StrictLoader(text)
    try:
        return YamlDocument(loader.get_single_node())
    except yaml.MarkedYAMLError as exc:
        raise _error(exc) from None
    except yaml.YAMLError as exc:
        raise YamlError(f"invalid YAML: {exc}") from None
    finally:
        loader.dispose()
