"""Every valid document survives a JSON round trip unchanged."""

from typing import Any

import pytest
from hypothesis import given
from pydantic import BaseModel

import magistrate_contracts
from magistrate_contracts import Case, CaseOutcome, CaseRequest, RunArtifact, SuiteConfig
from tests.contracts import strategies


def assert_round_trip(model: type[BaseModel], document: dict[str, Any]) -> None:
    original = model.model_validate(document)

    assert model.model_validate_json(original.model_dump_json()) == original


@given(strategies.cases)
def test_case_round_trip(document: dict[str, Any]) -> None:
    assert_round_trip(Case, document)


@given(strategies.case_requests)
def test_case_request_round_trip(document: dict[str, Any]) -> None:
    assert_round_trip(CaseRequest, document)


@given(strategies.case_outcomes)
def test_case_outcome_round_trip(document: dict[str, Any]) -> None:
    assert_round_trip(CaseOutcome, document)


@given(strategies.suite_configs)
def test_suite_config_round_trip(document: dict[str, Any]) -> None:
    assert_round_trip(SuiteConfig, document)


@given(strategies.run_artifacts)
def test_run_artifact_round_trip(document: dict[str, Any]) -> None:
    assert_round_trip(RunArtifact, document)


@pytest.mark.parametrize(
    "name", ["Case", "CaseRequest", "CaseOutcome", "SuiteConfig", "RunArtifact"]
)
def test_contracts_are_exported_from_the_top_of_the_package(name: str) -> None:
    assert name in magistrate_contracts.__all__
    assert isinstance(getattr(magistrate_contracts, name), type)
