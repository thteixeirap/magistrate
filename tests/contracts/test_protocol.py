"""`CaseRequest`, `CaseOutcome` and their parts (CT-05, PRD §7.3)."""

import json

import pytest
from pydantic import ValidationError

from magistrate_contracts.protocol import CaseOutcome, CaseRequest, ExecutionMode
from tests.contracts.helpers import VALID_ULID, error_locations, load_example

# ------------------------------------------------------------------ CaseOutcome


def test_prd_outcome_is_valid() -> None:
    outcome = CaseOutcome.model_validate(load_example("case-outcome.v1.json"))

    assert outcome.measurements == {"tests_passed": 1, "reviewer_score": 0.82, "iterations": 3}
    assert outcome.trace_ref is not None
    assert outcome.trace_ref.system == "chronicle"
    assert outcome.error is None


def test_schema_version_defaults_to_one() -> None:
    assert CaseOutcome.model_validate_json("{}").schema_version == 1


def test_unreported_usage_is_none_not_zero() -> None:
    outcome = CaseOutcome.model_validate({"usage": {"input_tokens": 10}})

    assert outcome.usage.input_tokens == 10
    assert outcome.usage.output_tokens is None
    assert outcome.usage.cost_usd is None


@pytest.mark.parametrize(
    ("document", "location"),
    [
        ('{"usage": {"cost_usd": -0.01}}', "usage.cost_usd"),
        ('{"usage": {"input_tokens": -1}}', "usage.input_tokens"),
        ('{"measurements": {"tests_passed": true}}', "measurements.tests_passed"),
        ('{"measurements": {"score": NaN}}', "measurements.score"),
        ('{"measurements": {"score": Infinity}}', "measurements.score"),
        ('{"measurements": {"score": "0.8"}}', "measurements.score"),
        ('{"trace_ref": {"system": "x", "id": "y", "url": "file:///etc/passwd"}}', "trace_ref.url"),
        ('{"error": {"type": "", "message": "m"}}', "error.type"),
    ],
)
def test_invalid_outcome_fields_are_pointed_at(document: str, location: str) -> None:
    with pytest.raises(ValidationError) as excinfo:
        CaseOutcome.model_validate_json(document)

    assert error_locations(excinfo) == [location]


def test_agent_failure_is_a_valid_outcome() -> None:
    outcome = CaseOutcome.model_validate(
        {
            "output": None,
            "error": {"type": "max_iterations", "message": "gave up after 8 iterations"},
        }
    )

    assert outcome.output is None
    assert outcome.error is not None
    assert outcome.error.type == "max_iterations"


def test_unknown_outcome_field_is_dropped() -> None:
    outcome = CaseOutcome.model_validate({"ttft_ms": 120})

    assert "ttft_ms" not in outcome.model_dump()


def test_trace_ref_url_is_preserved() -> None:
    url = "http://localhost:3000/tasks/task_01JD"
    outcome = CaseOutcome.model_validate(
        {"trace_ref": {"system": "chronicle", "id": "t", "url": url}}
    )

    assert json.loads(outcome.model_dump_json())["trace_ref"]["url"] == url


def test_outcome_future_schema_version() -> None:
    with pytest.raises(ValidationError, match=r"CaseOutcome: unsupported schema_version 2"):
        CaseOutcome.model_validate({"schema_version": 2})


# ------------------------------------------------------------------ CaseRequest


def minimal_request(**overrides: object) -> dict[str, object]:
    return {"run_id": VALID_ULID, "case": {"id": "a", "input": {}}} | overrides


def test_prd_request_is_valid() -> None:
    request = CaseRequest.model_validate(load_example("case-request.v1.json"))

    assert request.mode is ExecutionMode.HYBRID
    assert request.baseline_trace_ref is not None
    assert request.baseline_trace_ref.system == "chronicle"
    assert request.case.id == "fizzbuzz-py-001"


def test_request_defaults() -> None:
    request = CaseRequest.model_validate(minimal_request())

    assert request.mode is ExecutionMode.LIVE
    assert request.repetition == 0
    assert request.trace_context is None
    assert request.baseline_trace_ref is None


def test_invalid_mode_lists_the_accepted_modes() -> None:
    with pytest.raises(ValidationError) as excinfo:
        CaseRequest.model_validate(minimal_request(mode="record"))

    assert error_locations(excinfo) == ["mode"]
    message = str(excinfo.value)
    assert all(mode in message for mode in ("live", "replay", "hybrid", "fake"))


@pytest.mark.parametrize(
    ("overrides", "location"),
    [
        ({"trace_context": {"traceparent": "abc"}}, "trace_context.traceparent"),
        ({"run_id": "01JDX..."}, "run_id"),
        ({"repetition": -1}, "repetition"),
        ({"baseline_trace_ref": {"system": "chronicle"}}, "baseline_trace_ref.id"),
    ],
)
def test_invalid_request_fields_are_pointed_at(overrides: dict[str, object], location: str) -> None:
    with pytest.raises(ValidationError) as excinfo:
        CaseRequest.model_validate(minimal_request(**overrides))

    assert error_locations(excinfo) == [location]


def test_unknown_fields_are_dropped_at_the_top_and_inside_the_case() -> None:
    request = CaseRequest.model_validate(
        minimal_request(priority="high", case={"id": "a", "input": {}, "weight": 2})
    )

    dumped = request.model_dump()
    assert "priority" not in dumped
    assert "weight" not in dumped["case"]
