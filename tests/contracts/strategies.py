"""Hypothesis strategies that generate valid contract documents (as plain JSON data)."""

from datetime import UTC
from typing import Any

from hypothesis import strategies as st

from magistrate_contracts.protocol import ExecutionMode

case_ids = st.from_regex(r"\A[A-Za-z0-9][A-Za-z0-9._:-]{0,20}\Z")
ulids = st.from_regex(r"\A[0-7][0-9A-HJKMNP-TV-Z]{25}\Z")
sha256s = st.from_regex(r"\Asha256:[0-9a-f]{64}\Z")
traceparents = st.from_regex(r"\A[0-9a-f]{2}-[0-9a-f]{32}-[0-9a-f]{16}-[0-9a-f]{2}\Z")
non_empty_text = st.text(min_size=1, max_size=20)
finite_floats = st.floats(allow_nan=False, allow_infinity=False)
non_negative_floats = st.floats(min_value=0, allow_nan=False, allow_infinity=False)
non_negative_ints = st.integers(min_value=0, max_value=10**9)
urls = st.builds(
    lambda host, path: f"https://{host}/{path}",
    st.from_regex(r"\A[a-z]{1,10}\Z"),
    st.from_regex(r"\A[a-z0-9_/]{0,15}\Z"),
)

json_values: st.SearchStrategy[Any] = st.recursive(
    st.none() | st.booleans() | st.integers() | finite_floats | st.text(max_size=10),
    lambda children: (
        st.lists(children, max_size=3) | st.dictionaries(st.text(max_size=5), children, max_size=3)
    ),
    max_leaves=10,
)
json_objects = st.dictionaries(st.text(max_size=5), json_values, max_size=3)


def optional(strategy: st.SearchStrategy[Any]) -> st.SearchStrategy[Any]:
    return st.none() | strategy


trace_refs = st.fixed_dictionaries(
    {"system": non_empty_text, "id": non_empty_text}, optional={"url": optional(urls)}
)

cases = st.fixed_dictionaries(
    {"id": case_ids, "input": json_objects},
    optional={
        "expected": json_values,
        "tags": st.lists(non_empty_text, unique=True, max_size=3),
        "metadata": json_objects,
    },
)

case_requests = st.fixed_dictionaries(
    {"run_id": ulids, "case": cases},
    optional={
        "mode": st.sampled_from([mode.value for mode in ExecutionMode]),
        "repetition": non_negative_ints,
        "trace_context": st.fixed_dictionaries(
            {"traceparent": traceparents}, optional={"tracestate": optional(st.text(max_size=10))}
        ),
        "baseline_trace_ref": optional(trace_refs),
    },
)

usages = st.fixed_dictionaries(
    {},
    optional={
        "input_tokens": optional(non_negative_ints),
        "output_tokens": optional(non_negative_ints),
        "cache_read_tokens": optional(non_negative_ints),
        "cache_write_tokens": optional(non_negative_ints),
        "cost_usd": optional(non_negative_floats),
    },
)

case_outcomes = st.fixed_dictionaries(
    {},
    optional={
        "case_id": optional(case_ids),
        "output": json_values,
        "usage": usages,
        "measurements": st.dictionaries(non_empty_text, finite_floats | st.integers(), max_size=3),
        "trace_ref": optional(trace_refs),
        "error": optional(
            st.fixed_dictionaries({"type": non_empty_text, "message": non_empty_text})
        ),
    },
)

targets = st.one_of(
    st.fixed_dictionaries(
        {
            "kind": st.just("python"),
            "entrypoint": st.from_regex(r"\A[a-z_]{1,8}(\.[a-z_]{1,8}){0,2}:[a-z_]{1,8}\Z"),
        }
    ),
    st.fixed_dictionaries(
        {"kind": st.just("shell"), "command": st.lists(non_empty_text, min_size=1, max_size=3)},
        optional={
            "cwd": optional(non_empty_text),
            "env": st.dictionaries(st.text(max_size=5), st.text(max_size=5), max_size=2),
        },
    ),
    st.fixed_dictionaries(
        {"kind": st.just("http"), "url": urls},
        optional={"headers": st.dictionaries(st.text(max_size=5), st.text(max_size=5), max_size=2)},
    ),
).map(lambda target: target | {"mode": "live"})

positive_floats = st.floats(min_value=0.001, max_value=1e6, allow_nan=False)
positive_ints = st.integers(min_value=1, max_value=10_000)

metrics = st.lists(
    st.fixed_dictionaries(
        {"name": non_empty_text, "kind": non_empty_text},
        optional={
            "critical": st.booleans(),
            "direction": st.sampled_from(["higher_is_better", "lower_is_better"]),
            "field": non_empty_text,
            "judge": json_objects,
        },
    ),
    min_size=1,
    max_size=3,
    unique_by=lambda metric: metric["name"],
)

suite_configs = st.fixed_dictionaries(
    {
        "suite": case_ids,
        "target": targets,
        "dataset": st.fixed_dictionaries(
            {"path": non_empty_text},
            optional={
                "sample": optional(
                    st.fixed_dictionaries(
                        {"strategy": st.sampled_from(["random", "stratified"]), "n": positive_ints},
                        optional={"by": optional(non_empty_text)},
                    )
                )
            },
        ),
        "metrics": metrics,
    },
    optional={
        "run": st.fixed_dictionaries(
            {},
            optional={
                "concurrency": positive_ints,
                "repetitions": positive_ints,
                "timeout_s": positive_floats,
                "max_cost_usd": optional(positive_floats),
            },
        ),
        "stats": st.fixed_dictionaries(
            {},
            optional={
                "method": st.sampled_from(["auto", "paired_bootstrap", "mcnemar"]),
                "resamples": positive_ints,
                "confidence": st.floats(min_value=0.5, max_value=0.999),
                "min_effect": non_negative_floats,
                "seed": optional(st.integers()),
            },
        ),
        "gate": st.fixed_dictionaries(
            {
                "fail_on": st.lists(
                    st.sampled_from(["regressed_critical", "regressed_any"]), max_size=2
                )
            }
        ),
    },
)

utc_datetimes = st.datetimes(timezones=st.just(UTC)).map(lambda moment: moment.isoformat())


def _ci(bounds: tuple[float, float], level: float) -> dict[str, float]:
    low, high = sorted(bounds)
    return {"low": low, "high": high, "level": level}


confidence_intervals = st.builds(
    _ci, st.tuples(finite_floats, finite_floats), st.floats(min_value=0.5, max_value=0.999)
)

case_results = st.fixed_dictionaries(
    {
        "case_id": case_ids,
        "repetition": st.integers(min_value=0, max_value=5),
        "outcome": optional(case_outcomes),
        "latency_ms": non_negative_floats,
    },
    optional={
        "scores": st.dictionaries(non_empty_text, optional(finite_floats), max_size=3),
        "infra_error": optional(
            st.fixed_dictionaries({"detail": non_empty_text}, optional={"attempts": positive_ints})
        ),
    },
)

run_artifacts = st.fixed_dictionaries(
    {
        "run_id": ulids,
        "created_at": utc_datetimes,
        "suite": case_ids,
        "mode": st.sampled_from([mode.value for mode in ExecutionMode]),
        "config_hash": sha256s,
        "dataset_hash": sha256s,
        "cases": st.lists(
            case_results,
            max_size=4,
            unique_by=lambda result: (result["case_id"], result["repetition"]),
        ),
        "totals": st.fixed_dictionaries(
            {
                "cost_usd": non_negative_floats,
                "duration_s": non_negative_floats,
                "error_rate": st.floats(min_value=0, max_value=1),
            }
        ),
    },
    optional={
        "derived_from": optional(ulids),
        "git": optional(
            st.fixed_dictionaries(
                {},
                optional={
                    "commit": optional(non_empty_text),
                    "branch": optional(non_empty_text),
                    "pr": optional(positive_ints),
                },
            )
        ),
        "target_version": optional(non_empty_text),
        "aggregates": st.dictionaries(
            non_empty_text,
            st.fixed_dictionaries(
                {"n": non_negative_ints},
                optional={"mean": optional(finite_floats), "ci": optional(confidence_intervals)},
            ),
            max_size=3,
        ),
    },
)
