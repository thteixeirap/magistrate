"""Annotated types, base models and the schema_version check shared by every contract."""

from datetime import UTC, datetime
from typing import ClassVar, Literal

import pytest
from pydantic import TypeAdapter, ValidationError

from magistrate_contracts._base import (
    CaseId,
    ContractModel,
    FiniteNumber,
    HttpUrlStr,
    NonNegativeInt,
    NonNegativeNumber,
    Sha256,
    Tags,
    Traceparent,
    Ulid,
    UtcDatetime,
    WireModel,
)

VALID_ULID = "01JDX3M4Q8Z5K7N2P9R6T0VWYB"
VALID_TRACEPARENT = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"


def accepts(annotation: object, value: object) -> bool:
    try:
        TypeAdapter[object](annotation).validate_python(value)  # type: ignore[arg-type]
    except ValidationError:
        return False
    return True


@pytest.mark.parametrize(
    ("annotation", "value", "expected"),
    [
        (CaseId, "refund-007", True),
        (CaseId, "fizzbuzz-py-001", True),
        (CaseId, "a.b_c:d-e", True),
        (CaseId, "x" * 128, True),
        (CaseId, "x" * 129, False),
        (CaseId, "refund 007", False),
        (CaseId, "-leading-dash", False),
        (CaseId, "", False),
        (Ulid, VALID_ULID, True),
        (Ulid, VALID_ULID.lower(), False),
        (Ulid, "01JDX...", False),
        (Ulid, "81JDX3M4Q8Z5K7N2P9R6T0VWYB", False),  # first char > 7 overflows 128 bits
        (Ulid, "01JDX3M4Q8Z5K7N2P9R6T0VWYI", False),  # I is not Crockford base32
        (Sha256, "sha256:" + "a" * 64, True),
        (Sha256, "sha256:" + "A" * 64, False),
        (Sha256, "abc123", False),
        (Traceparent, VALID_TRACEPARENT, True),
        (Traceparent, "abc", False),
        (HttpUrlStr, "http://localhost:3000/tasks/task_01JD", True),
        (HttpUrlStr, "https://example.com", True),
        (HttpUrlStr, "file:///etc/passwd", False),
        (HttpUrlStr, "https://", False),
        (FiniteNumber, 1, True),
        (FiniteNumber, -0.5, True),
        (FiniteNumber, True, False),
        (FiniteNumber, "1", False),
        (FiniteNumber, float("nan"), False),
        (FiniteNumber, float("inf"), False),
        (NonNegativeNumber, 0, True),
        (NonNegativeNumber, -0.01, False),
        (NonNegativeInt, 0, True),
        (NonNegativeInt, -1, False),
        (NonNegativeInt, 1.5, False),
        (NonNegativeInt, True, False),
        (Tags, ["py", "pt-br"], True),
        (Tags, [], True),
        (Tags, ["py", "py"], False),
        (Tags, [""], False),
    ],
)
def test_annotated_types(annotation: object, value: object, expected: bool) -> None:
    assert accepts(annotation, value) is expected


def test_url_is_kept_verbatim() -> None:
    class Probe(WireModel):
        url: HttpUrlStr

    url = "http://LOCALHOST:3000/tasks/task_01JD"

    probe = Probe.model_validate_json(f'{{"url": "{url}"}}')

    assert probe.model_dump_json() == f'{{"url":"{url}"}}'


class Stamp(WireModel):
    at: UtcDatetime


@pytest.mark.parametrize("raw", ["2026-11-25T12:00:00Z", "2026-11-25T12:00:00+00:00"])
def test_utc_timestamps_are_accepted_and_serialized_with_z(raw: str) -> None:
    stamp = Stamp.model_validate_json(f'{{"at": "{raw}"}}')

    assert stamp.at == datetime(2026, 11, 25, 12, tzinfo=UTC)
    assert stamp.model_dump_json() == '{"at":"2026-11-25T12:00:00Z"}'


@pytest.mark.parametrize("raw", ["2026-11-25T12:00:00", "2026-11-25T09:00:00-03:00"])
def test_naive_or_non_utc_timestamps_are_rejected(raw: str) -> None:
    with pytest.raises(ValidationError) as excinfo:
        Stamp.model_validate_json(f'{{"at": "{raw}"}}')

    assert excinfo.value.errors()[0]["loc"] == ("at",)


class Versioned(ContractModel):
    SUPPORTED_SCHEMA_VERSIONS: ClassVar[tuple[int, ...] | None] = (1,)
    schema_version: Literal[1] = 1


def test_schema_version_defaults_to_one() -> None:
    assert Versioned.model_validate({}).schema_version == 1


@pytest.mark.parametrize("received", [2, 0, True, 1.0, "1"])
def test_unsupported_schema_version_names_contract_and_versions(received: object) -> None:
    with pytest.raises(ValidationError) as excinfo:
        Versioned.model_validate({"schema_version": received})

    message = str(excinfo.value)
    assert "Versioned" in message
    assert f"unsupported schema_version {received!r}" in message
    assert "supported versions: [1]" in message


def test_contract_model_rejects_unknown_fields_and_is_frozen() -> None:
    with pytest.raises(ValidationError, match="extra_field"):
        Versioned.model_validate({"extra_field": 1})

    versioned = Versioned()
    with pytest.raises(ValidationError):
        versioned.schema_version = 1


def test_wire_model_drops_unknown_fields() -> None:
    class Message(WireModel):
        known: int

    message = Message.model_validate({"known": 1, "unknown": 2})

    assert message.model_dump() == {"known": 1}
