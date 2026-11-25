"""Classification of target responses over shell and HTTP (CT-06)."""

import json
from typing import assert_never

import pytest

from magistrate_contracts.protocol import CaseRequest
from magistrate_contracts.transport import (
    Executed,
    InfraFailure,
    ProtocolViolation,
    TargetResult,
    classify_http,
    classify_shell,
)
from tests.contracts.helpers import VALID_ULID, load_example

REQUEST = CaseRequest.model_validate(
    {"run_id": VALID_ULID, "case": {"id": "fizzbuzz-py-001", "input": {}}}
)
OUTCOME = json.dumps(load_example("case-outcome.v1.json")).encode()


def outcome_bytes(**fields: object) -> bytes:
    return json.dumps(fields).encode()


def describe(result: TargetResult) -> str:
    """Exhaustive match: mypy fails here if a new result type is added and not handled."""
    match result:
        case Executed():
            return "executed"
        case InfraFailure():
            return "infra"
        case ProtocolViolation():
            return "violation"
        case _:
            assert_never(result)


# ------------------------------------------------------------------ shell


def test_shell_exit_zero_with_valid_outcome_is_executed() -> None:
    result = classify_shell(REQUEST, 0, OUTCOME)

    assert isinstance(result, Executed)
    assert result.retryable is False
    assert result.outcome.measurements["reviewer_score"] == 0.82


def test_shell_trailing_whitespace_is_fine() -> None:
    assert describe(classify_shell(REQUEST, 0, OUTCOME + b"\n\n  ")) == "executed"


def test_shell_agent_failure_is_still_executed() -> None:
    stdout = outcome_bytes(output=None, error={"type": "max_iterations", "message": "gave up"})

    result = classify_shell(REQUEST, 0, stdout)

    assert isinstance(result, Executed)
    assert result.outcome.error is not None


@pytest.mark.parametrize("exit_code", [1, 2, 137, -9])
def test_shell_non_zero_exit_is_retryable_infra_failure(exit_code: int) -> None:
    result = classify_shell(REQUEST, exit_code, OUTCOME)

    assert isinstance(result, InfraFailure)
    assert result.retryable is True
    assert result.exit_code == exit_code
    assert str(exit_code) in result.detail


def test_shell_log_line_before_the_outcome_is_a_violation() -> None:
    result = classify_shell(REQUEST, 0, b"INFO starting task\n" + OUTCOME)

    assert isinstance(result, ProtocolViolation)
    assert result.retryable is False
    assert "stdout must contain only the CaseOutcome" in result.detail


@pytest.mark.parametrize("stdout", [b"", b"   \n"])
def test_shell_empty_stdout_is_a_violation(stdout: bytes) -> None:
    result = classify_shell(REQUEST, 0, stdout)

    assert isinstance(result, ProtocolViolation)
    assert "empty" in result.detail


def test_shell_non_utf8_is_a_violation() -> None:
    result = classify_shell(REQUEST, 0, b"\xff\xfe{}")

    assert isinstance(result, ProtocolViolation)
    assert "UTF-8" in result.detail


def test_shell_json_that_is_not_an_outcome_points_at_the_field() -> None:
    result = classify_shell(REQUEST, 0, outcome_bytes(usage={"cost_usd": -1}))

    assert isinstance(result, ProtocolViolation)
    assert "usage.cost_usd" in result.detail


def test_shell_future_schema_version_is_a_violation() -> None:
    result = classify_shell(REQUEST, 0, outcome_bytes(schema_version=2))

    assert isinstance(result, ProtocolViolation)
    assert "unsupported schema_version 2" in result.detail
    assert "supported versions: [1]" in result.detail


def test_mismatched_case_id_is_a_violation_naming_both_ids() -> None:
    result = classify_shell(REQUEST, 0, outcome_bytes(case_id="fizzbuzz-py-002"))

    assert isinstance(result, ProtocolViolation)
    assert "fizzbuzz-py-002" in result.detail
    assert "fizzbuzz-py-001" in result.detail


def test_missing_case_id_is_filled_from_the_request() -> None:
    result = classify_shell(REQUEST, 0, outcome_bytes(output="ok"))

    assert isinstance(result, Executed)
    assert result.outcome.case_id == "fizzbuzz-py-001"


# ------------------------------------------------------------------ HTTP


def test_http_200_with_valid_outcome_is_executed() -> None:
    assert describe(classify_http(REQUEST, 200, OUTCOME)) == "executed"


def test_http_200_with_invalid_body_is_a_violation() -> None:
    result = classify_http(REQUEST, 200, b"<html>oops</html>")

    assert isinstance(result, ProtocolViolation)
    assert "response body" in result.detail


@pytest.mark.parametrize(
    ("status", "expected", "retryable"),
    [
        (408, "infra", True),
        (429, "infra", True),
        (500, "infra", True),
        (503, "infra", True),
        (599, "infra", True),
        (201, "violation", False),
        (301, "violation", False),
        (400, "violation", False),
        (404, "violation", False),
        (422, "violation", False),
    ],
)
def test_http_status_classification(status: int, expected: str, retryable: bool) -> None:
    result = classify_http(REQUEST, status, b"")

    assert describe(result) == expected
    assert result.retryable is retryable
    assert not isinstance(result, Executed)
    assert str(status) in result.detail
    if isinstance(result, InfraFailure):
        assert result.status == status
