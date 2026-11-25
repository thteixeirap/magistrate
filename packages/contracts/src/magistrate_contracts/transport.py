"""Classification of a target's response (CT-06), shared by the runner and target authors.

Pure functions, no I/O: the caller runs the subprocess or the HTTP request, applies its own
timeout (a timeout is an `InfraFailure` it builds itself) and hands the raw result here.
"""

from dataclasses import dataclass
from typing import ClassVar

from pydantic import ValidationError

from magistrate_contracts.protocol import CaseOutcome, CaseRequest

__all__ = [
    "RETRYABLE_HTTP_STATUSES",
    "Executed",
    "InfraFailure",
    "ProtocolViolation",
    "TargetResult",
    "classify_http",
    "classify_shell",
]

RETRYABLE_HTTP_STATUSES = frozenset({408, 429})
"""Besides every 5xx."""


@dataclass(frozen=True, slots=True)
class Executed:
    """The case ran. The agent may still have failed: see `outcome.error`."""

    outcome: CaseOutcome
    retryable: ClassVar[bool] = False


@dataclass(frozen=True, slots=True)
class InfraFailure:
    """The target could not run the case (crash, overload, timeout). Eligible for retry."""

    detail: str
    exit_code: int | None = None
    status: int | None = None
    retryable: ClassVar[bool] = True


@dataclass(frozen=True, slots=True)
class ProtocolViolation:
    """The target answered, but not as the protocol requires. Retrying would not help."""

    detail: str
    retryable: ClassVar[bool] = False


TargetResult = Executed | InfraFailure | ProtocolViolation


def classify_shell(request: CaseRequest, exit_code: int, stdout: bytes) -> TargetResult:
    """Exit code 0 means executed; anything else, including death by signal, is infrastructure."""
    if exit_code != 0:
        return InfraFailure(f"target exited with code {exit_code}", exit_code=exit_code)
    return _parse_outcome(
        request,
        stdout,
        where="stdout",
        hint="stdout must contain only the CaseOutcome JSON; write logs to stderr",
    )


def classify_http(request: CaseRequest, status: int, body: bytes) -> TargetResult:
    """200 means executed; 408, 429 and 5xx are infrastructure; any other status is a violation."""
    if status == 200:
        return _parse_outcome(
            request,
            body,
            where="response body",
            hint="the body must be exactly one CaseOutcome JSON document",
        )
    if status in RETRYABLE_HTTP_STATUSES or 500 <= status <= 599:
        return InfraFailure(f"target responded with HTTP {status}", status=status)
    return ProtocolViolation(
        f"target responded with HTTP {status}; expected 200 with a CaseOutcome, "
        "or 408, 429 or 5xx for failures worth retrying"
    )


def _parse_outcome(request: CaseRequest, payload: bytes, *, where: str, hint: str) -> TargetResult:
    try:
        text = payload.decode("utf-8")
    except UnicodeDecodeError as exc:
        return ProtocolViolation(f"{where} is not valid UTF-8 ({exc.reason}); {hint}")
    if not text.strip():
        return ProtocolViolation(f"{where} is empty; {hint}")

    try:
        outcome = CaseOutcome.model_validate_json(text)
    except ValidationError as exc:
        if any(error["type"] == "json_invalid" for error in exc.errors()):
            return ProtocolViolation(f"{where} is not a single JSON document; {hint}")
        return ProtocolViolation(f"{where} is not a valid CaseOutcome: {exc}")

    expected = request.case.id
    if outcome.case_id is None:
        return Executed(outcome.model_copy(update={"case_id": expected}))
    if outcome.case_id != expected:
        return ProtocolViolation(
            f"outcome case_id {outcome.case_id!r} does not match the request case {expected!r}"
        )
    return Executed(outcome)
