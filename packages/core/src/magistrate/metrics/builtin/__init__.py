"""The built-in metric kinds (design D3, D10): a table in code, so `builtin.` stays reserved.

`builtin.judge` is also built in, but lives in `magistrate.judge` and is added to this table by
the registry (`registry._builtins`): importing it here would be an import cycle.
"""

from collections.abc import Mapping
from types import MappingProxyType

from magistrate.metrics.base import MetricPlugin
from magistrate.metrics.builtin.execution import COST, FIELD, LATENCY, NO_ERROR
from magistrate.metrics.builtin.matching import CONTAINS, EXACT_MATCH, REGEX
from magistrate.metrics.builtin.rouge import SIMILARITY
from magistrate.metrics.builtin.schema import JSON_SCHEMA
from magistrate.metrics.builtin.tools import TOOL_ARGS, TOOL_NAME, TOOL_STEPS

__all__ = ["BUILTINS"]

BUILTINS: Mapping[str, MetricPlugin] = MappingProxyType(
    {
        "builtin.contains": CONTAINS,
        "builtin.cost": COST,
        "builtin.exact_match": EXACT_MATCH,
        "builtin.field": FIELD,
        "builtin.json_schema": JSON_SCHEMA,
        "builtin.latency": LATENCY,
        "builtin.no_error": NO_ERROR,
        "builtin.regex": REGEX,
        "builtin.similarity": SIMILARITY,
        "builtin.tool_args": TOOL_ARGS,
        "builtin.tool_name": TOOL_NAME,
        "builtin.tool_steps": TOOL_STEPS,
    }
)
