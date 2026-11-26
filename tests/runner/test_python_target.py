"""Python target in process (design D6), with modules generated in `tmp_path`."""

import asyncio
import sys
import textwrap
import uuid
from pathlib import Path

import pytest

from magistrate.runner.targets import PythonTarget, TargetSetupError, classify_python
from magistrate_contracts import (
    CaseOutcome,
    CaseRequest,
    Executed,
    InfraFailure,
    ProtocolViolation,
    RequestCase,
    TargetResult,
)
from magistrate_contracts import PythonTarget as PythonTargetConfig
from tests.contracts.helpers import VALID_ULID

REQUEST = CaseRequest(run_id=VALID_ULID, case=RequestCase(id="c1", input={"q": 1}))


def module(tmp_path: Path, body: str) -> str:
    """Write a uniquely named module next to the config and return its name."""
    name = f"agent_{uuid.uuid4().hex}"
    (tmp_path / f"{name}.py").write_text(textwrap.dedent(body), encoding="utf-8")
    return name


def python_target(tmp_path: Path, entrypoint: str) -> PythonTarget:
    return PythonTarget(PythonTargetConfig(kind="python", entrypoint=entrypoint), tmp_path)


def run_attempts(target: PythonTarget, count: int = 1) -> list[TargetResult]:
    async def scenario() -> list[TargetResult]:
        await target.prepare()
        try:
            return [(await target.attempt(REQUEST)).result for _ in range(count)]
        finally:
            await target.aclose()

    return asyncio.run(scenario())


def test_valid_async_function(tmp_path: Path) -> None:
    name = module(
        tmp_path,
        """
        from magistrate_contracts import CaseOutcome

        async def run(request):
            return CaseOutcome(output={"text": "ok"})
        """,
    )

    [result] = run_attempts(python_target(tmp_path, f"{name}:run"))

    assert isinstance(result, Executed)
    assert result.outcome.output == {"text": "ok"}
    assert result.outcome.case_id == "c1"


def test_dict_return_is_validated(tmp_path: Path) -> None:
    name = module(tmp_path, "async def run(request):\n    return {'output': request.case.input}\n")

    [result] = run_attempts(python_target(tmp_path, f"{name}:run"))

    assert isinstance(result, Executed)
    assert result.outcome.output == {"q": 1}


def test_config_dir_is_removed_from_sys_path_on_close(tmp_path: Path) -> None:
    name = module(tmp_path, "async def run(request):\n    return {}\n")

    run_attempts(python_target(tmp_path, f"{name}:run"))

    assert str(tmp_path) not in sys.path


def test_synchronous_function_is_a_setup_error(tmp_path: Path) -> None:
    name = module(tmp_path, "def run(request):\n    return {}\n")

    with pytest.raises(TargetSetupError, match="must be an async function"):
        asyncio.run(python_target(tmp_path, f"{name}:run").prepare())


@pytest.mark.parametrize(
    ("entrypoint", "message"),
    [
        ("simple_agent.nao_existe:run", "cannot import target.entrypoint simple_agent.nao_existe"),
        ("{module}:missing", "module has no attribute 'missing'"),
    ],
)
def test_missing_module_or_attribute_is_a_setup_error(
    tmp_path: Path, entrypoint: str, message: str
) -> None:
    name = module(tmp_path, "async def run(request):\n    return {}\n")

    target = python_target(tmp_path, entrypoint.format(module=name))

    with pytest.raises(TargetSetupError, match=message):
        asyncio.run(target.prepare())


def test_module_failing_at_import_is_a_setup_error(tmp_path: Path) -> None:
    name = module(tmp_path, "raise RuntimeError('boom')\n")

    with pytest.raises(TargetSetupError, match="RuntimeError: boom"):
        asyncio.run(python_target(tmp_path, f"{name}:run").prepare())


def test_exception_then_success(tmp_path: Path) -> None:
    name = module(
        tmp_path,
        """
        calls = []

        async def run(request):
            calls.append(1)
            if len(calls) == 1:
                raise RuntimeError("secret detail of the case")
            return {"output": "second"}
        """,
    )

    first, second = run_attempts(python_target(tmp_path, f"{name}:run"), count=2)

    assert isinstance(first, InfraFailure)
    assert first.detail == "target raised RuntimeError"
    assert isinstance(second, Executed)
    assert second.outcome.output == "second"


def test_traceback_goes_to_diagnostics_only(tmp_path: Path) -> None:
    name = module(tmp_path, "async def run(request):\n    raise ValueError('boom')\n")
    target = python_target(tmp_path, f"{name}:run")

    async def scenario() -> str:
        await target.prepare()
        response = await target.attempt(REQUEST)
        assert isinstance(response.result, InfraFailure)
        assert "boom" not in response.result.detail
        return response.diagnostics

    assert "ValueError: boom" in asyncio.run(scenario())


def test_invalid_return_is_a_protocol_violation(tmp_path: Path) -> None:
    name = module(tmp_path, "async def run(request):\n    return 'ok'\n")

    [result] = run_attempts(python_target(tmp_path, f"{name}:run"))

    assert isinstance(result, ProtocolViolation)
    assert "returned a str" in result.detail


def test_slow_function_is_cancelled_by_the_caller_timeout(tmp_path: Path) -> None:
    name = module(
        tmp_path,
        """
        import asyncio
        cancelled = []

        async def run(request):
            try:
                await asyncio.sleep(10)
            except asyncio.CancelledError:
                cancelled.append(True)
                raise
        """,
    )
    target = python_target(tmp_path, f"{name}:run")

    async def scenario() -> None:
        await target.prepare()
        async with asyncio.timeout(0.05):
            await target.attempt(REQUEST)

    with pytest.raises(TimeoutError):
        asyncio.run(scenario())
    assert sys.modules[name].cancelled == [True]


def test_attempt_requires_prepare(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="prepare"):
        asyncio.run(python_target(tmp_path, "agent:run").attempt(REQUEST))


# ------------------------------------------------------------------ classify_python


def test_missing_case_id_is_filled_in() -> None:
    result = classify_python(REQUEST, CaseOutcome(output=1))

    assert isinstance(result, Executed)
    assert result.outcome.case_id == "c1"


def test_other_case_id_is_a_violation() -> None:
    result = classify_python(REQUEST, CaseOutcome(case_id="c2"))

    assert isinstance(result, ProtocolViolation)
    assert "'c2'" in result.detail


def test_matching_case_id_is_kept() -> None:
    outcome = CaseOutcome(case_id="c1", output=1)

    result = classify_python(REQUEST, outcome)

    assert isinstance(result, Executed)
    assert result.outcome is outcome


def test_invalid_dict_names_the_field_but_not_the_value() -> None:
    result = classify_python(REQUEST, {"usage": {"cost_usd": "very-secret-value"}})

    assert isinstance(result, ProtocolViolation)
    assert "usage.cost_usd" in result.detail
    assert "very-secret-value" not in result.detail


def test_unsupported_schema_version_is_a_violation() -> None:
    assert isinstance(classify_python(REQUEST, {"schema_version": 2}), ProtocolViolation)
