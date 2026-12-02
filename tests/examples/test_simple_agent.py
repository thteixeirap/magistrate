"""`examples/simple-agent`: the logic, the two transports and the injected failures (D12)."""

import asyncio
import json
import subprocess
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from magistrate.cli import app
from magistrate_contracts import CaseOutcome, CaseRequest, RequestCase
from tests.contracts.helpers import VALID_ULID

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "simple-agent"
CASES = EXAMPLE / "datasets" / "cases.jsonl"


@pytest.fixture(autouse=True)
def _no_injected_failures(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SIMPLE_AGENT_FLAKY_DIR", raising=False)
    monkeypatch.delenv("SIMPLE_AGENT_FLAKY_RATE", raising=False)


def dataset() -> list[dict[str, object]]:
    return [json.loads(line) for line in CASES.read_text(encoding="utf-8").splitlines()]


def shell(
    request: CaseRequest, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "simple_agent"],
        input=request.model_dump_json(),
        capture_output=True,
        text=True,
        cwd=EXAMPLE,
        env={"PATH": "", **(env or {})},
        check=False,
    )


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("Quero o reembolso do pedido 123", {"tool": "create_refund", "args": {"order_id": "123"}}),
        ("Onde está o pedido 77?", {"tool": "track_order", "args": {"order_id": "77"}}),
        ("Quero cancelar a compra nº 4021", {"tool": "cancel_order", "args": {"order_id": "4021"}}),
        (
            "Esqueci a senha, ana@example.com",
            {"tool": "reset_password", "args": {"email": "ana@example.com"}},
        ),
        ("Qual o horário de atendimento?", {"tool": "talk_to_human", "args": {}}),
    ],
)
def test_logic_routes_messages(message: str, expected: dict[str, object]) -> None:
    from simple_agent.logic import answer

    assert answer({"message": message}) == expected


def test_dataset_has_fifty_valid_cases() -> None:
    result = CliRunner().invoke(
        app, ["dataset", "validate", "--config", str(EXAMPLE / "magistrate.shell.yaml"), "--json"]
    )

    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["cases"] == 50
    python = CliRunner().invoke(
        app, ["dataset", "validate", "-c", str(EXAMPLE / "magistrate.python.yaml"), "--json"]
    )
    assert json.loads(python.stdout)["dataset_hash"] == json.loads(result.stdout)["dataset_hash"]


def test_both_transports_give_the_same_outcome() -> None:
    from simple_agent.app import run

    for case in dataset()[:10]:
        request = CaseRequest(run_id=VALID_ULID, case=RequestCase.model_validate(case))

        in_process = asyncio.run(run(request))
        completed = shell(request)

        assert completed.returncode == 0, completed.stderr
        assert "simple-agent: case" in completed.stderr
        over_shell = CaseOutcome.model_validate_json(completed.stdout)
        assert over_shell.output == in_process.output
        assert over_shell.usage == in_process.usage
        assert over_shell.case_id == case["id"]


def test_choice_of_flaky_pairs_is_deterministic() -> None:
    from simple_agent.flaky import is_chosen

    ids = [str(case["id"]) for case in dataset()]
    first = [is_chosen(case_id, 0, 0.3) for case_id in ids]

    assert first == [is_chosen(case_id, 0, 0.3) for case_id in ids]
    assert 5 <= sum(first) <= 25
    assert not any(is_chosen(case_id, 0, 0) for case_id in ids)
    assert all(is_chosen(case_id, 0, 1) for case_id in ids)


def test_first_attempt_of_a_chosen_pair_fails_then_runs(tmp_path: Path) -> None:

    env = {"SIMPLE_AGENT_FLAKY_DIR": str(tmp_path / "shell"), "SIMPLE_AGENT_FLAKY_RATE": "1"}
    (tmp_path / "shell").mkdir()
    request = CaseRequest(run_id=VALID_ULID, case=RequestCase(id="c1", input={"message": "oi"}))

    first, second = shell(request, env), shell(request, env)

    assert first.returncode == 1
    assert "injected transient failure" in first.stderr
    assert second.returncode == 0
    assert (tmp_path / "shell" / "c1.0.failed").is_file()


def test_python_transport_fails_once_too(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from simple_agent.app import run

    monkeypatch.setenv("SIMPLE_AGENT_FLAKY_DIR", str(tmp_path))
    monkeypatch.setenv("SIMPLE_AGENT_FLAKY_RATE", "1")
    request = CaseRequest(run_id=VALID_ULID, case=RequestCase(id="c1", input={"message": "oi"}))

    with pytest.raises(RuntimeError, match="injected"):
        asyncio.run(run(request))
    assert asyncio.run(run(request)).output == {"tool": "talk_to_human", "args": {}}


# ------------------------------------------------------------------ the injected defect


def refund_cases() -> list[dict[str, object]]:
    return [case for case in dataset() if str(case["id"]).startswith("refund-")]


def test_degrade_is_off_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    from simple_agent import degrade
    from simple_agent.logic import answer

    monkeypatch.delenv(degrade.VARIABLE, raising=False)
    for case in dataset():
        case_input = case["input"]
        assert isinstance(case_input, dict)
        assert degrade.apply(case_input, answer(case_input)) == answer(case_input)


def test_degrade_gets_the_order_id_wrong_in_part_of_the_refunds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from simple_agent import degrade
    from simple_agent.logic import answer

    monkeypatch.setenv(degrade.VARIABLE, "args")
    changed = []
    for case in dataset():
        case_input = case["input"]
        assert isinstance(case_input, dict)
        good = answer(case_input)
        bad = degrade.apply(case_input, answer(case_input))
        if bad != good:
            changed.append(str(case["id"]))
            assert bad["tool"] == good["tool"] == "create_refund"
            assert bad["args"] != good["args"]
    assert 2 <= len(changed) < len(refund_cases())
    assert all(case_id.startswith("refund-") for case_id in changed)
    # deterministic: the same cases every time
    again = [
        str(case["id"])
        for case in dataset()
        if degrade.apply(case["input"], answer(case["input"])) != answer(case["input"])  # type: ignore[arg-type]
    ]
    assert again == changed


def test_degrade_reaches_both_transports(monkeypatch: pytest.MonkeyPatch) -> None:
    from simple_agent import degrade
    from simple_agent.app import run
    from simple_agent.logic import answer

    monkeypatch.setenv(degrade.VARIABLE, "args")
    chosen = next(
        case
        for case in refund_cases()
        if isinstance(case["input"], dict)
        and degrade.apply(case["input"], answer(case["input"])) != answer(case["input"])
    )
    request = CaseRequest(
        run_id=VALID_ULID,
        case=RequestCase(id=str(chosen["id"]), input=chosen["input"]),  # type: ignore[arg-type]
    )

    in_process = asyncio.run(run(request))
    completed = shell(request, {degrade.VARIABLE: "args"})

    assert completed.returncode == 0, completed.stderr
    assert CaseOutcome.model_validate_json(completed.stdout).output == in_process.output
    assert in_process.output != answer(request.case.input)
