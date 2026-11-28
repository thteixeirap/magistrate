"""Shell target: setup, protocol and process-tree termination (design D4)."""

import asyncio
import json
import os
import signal
import stat
import sys
import textwrap
import time
from pathlib import Path

import pytest

from magistrate.runner.targets import TargetSetupError
from magistrate.runner.targets.shell import ShellTarget
from magistrate.runner.trace import RunTrace
from magistrate_contracts import (
    CaseRequest,
    Executed,
    InfraFailure,
    ProtocolViolation,
    RequestCase,
)
from magistrate_contracts import ShellTarget as ShellTargetConfig
from tests.contracts.helpers import VALID_ULID

ECHO_AGENT = """
import json, os, sys
request = json.load(sys.stdin)
print("log line", file=sys.stderr)
print(json.dumps({"output": {"cwd": os.getcwd(), "mode": os.environ.get("AGENT_MODE"),
                             "path": os.environ.get("PATH"), "input": request["case"]["input"]}}))
"""


def request(case_id: str = "c1") -> CaseRequest:
    return CaseRequest(run_id=VALID_ULID, case=RequestCase(id=case_id, input={"q": 1}))


def write_agent(directory: Path, body: str, name: str = "agent.py") -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    path.write_text(textwrap.dedent(body), encoding="utf-8")
    return path


def shell_target(root: Path, command: list[str], **config: object) -> ShellTarget:
    return ShellTarget(
        ShellTargetConfig.model_validate({"kind": "shell", "command": command, **config}), root
    )


def run_attempt(
    target: ShellTarget, req: CaseRequest | None = None
) -> Executed | InfraFailure | ProtocolViolation:
    async def scenario() -> Executed | InfraFailure | ProtocolViolation:
        await target.prepare()
        try:
            return (await target.attempt(req or request())).result
        finally:
            await target.aclose()

    return asyncio.run(scenario())


def pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def wait_dead(pid: int, timeout_s: float = 3.0) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if not pid_alive(pid):
            return True
        time.sleep(0.02)
    return False


# ------------------------------------------------------------------ prepare


def test_case_is_executed_with_config_dir_as_cwd(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    suite = tmp_path / "suite"
    agent = write_agent(suite, ECHO_AGENT)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)

    result = run_attempt(shell_target(suite, [sys.executable, os.fspath(agent)]))

    assert isinstance(result, Executed)
    assert result.outcome.case_id == "c1"
    assert isinstance(result.outcome.output, dict)
    assert Path(str(result.outcome.output["cwd"])).resolve() == suite.resolve()
    assert result.outcome.output["input"] == {"q": 1}


def test_cwd_is_relative_to_the_config_dir(tmp_path: Path) -> None:
    agent = write_agent(tmp_path / "bin", ECHO_AGENT)

    result = run_attempt(shell_target(tmp_path, [sys.executable, os.fspath(agent)], cwd="bin"))

    assert isinstance(result, Executed)
    assert isinstance(result.outcome.output, dict)
    assert Path(str(result.outcome.output["cwd"])).resolve() == (tmp_path / "bin").resolve()


def test_env_overlays_the_runner_environment(tmp_path: Path) -> None:
    agent = write_agent(tmp_path, ECHO_AGENT)

    result = run_attempt(
        shell_target(tmp_path, [sys.executable, os.fspath(agent)], env={"AGENT_MODE": "eval"})
    )

    assert isinstance(result, Executed)
    assert isinstance(result.outcome.output, dict)
    assert result.outcome.output["mode"] == "eval"
    assert result.outcome.output["path"] == os.environ["PATH"]


def test_relative_command_resolves_against_cwd(tmp_path: Path) -> None:
    script = write_agent(tmp_path, f"#!{sys.executable}\n" + textwrap.dedent(ECHO_AGENT), "agent")
    script.chmod(script.stat().st_mode | stat.S_IXUSR)

    result = run_attempt(shell_target(tmp_path, ["./agent"]))

    assert isinstance(result, Executed)


@pytest.mark.parametrize(
    ("command", "config", "message"),
    [
        (["nao-existe-agent"], {}, "not found on PATH: nao-existe-agent"),
        (["./missing"], {}, "not an executable file"),
        (["agent"], {"cwd": "nope"}, "target.cwd is not a directory"),
    ],
)
def test_setup_errors_happen_before_any_case(
    tmp_path: Path, command: list[str], config: dict[str, object], message: str
) -> None:
    target = shell_target(tmp_path, command, **config)

    with pytest.raises(TargetSetupError, match=message):
        asyncio.run(target.prepare())


def test_attempt_requires_prepare(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="prepare"):
        asyncio.run(shell_target(tmp_path, ["agent"]).attempt(request()))


# ------------------------------------------------------------------ protocol


def test_log_line_on_stdout_is_a_protocol_violation(tmp_path: Path) -> None:
    agent = write_agent(tmp_path, 'import sys; sys.stdin.read(); print("starting"); print("{}")')

    result = run_attempt(shell_target(tmp_path, [sys.executable, os.fspath(agent)]))

    assert isinstance(result, ProtocolViolation)


def test_non_zero_exit_is_an_infrastructure_failure(tmp_path: Path) -> None:
    agent = write_agent(tmp_path, "import sys; sys.stdin.read(); sys.exit(3)")

    result = run_attempt(shell_target(tmp_path, [sys.executable, os.fspath(agent)]))

    assert isinstance(result, InfraFailure)
    assert result.exit_code == 3
    assert "code 3" in result.detail


def test_death_by_signal_is_an_infrastructure_failure(tmp_path: Path) -> None:
    agent = write_agent(tmp_path, "import os, signal; os.kill(os.getpid(), signal.SIGKILL)")

    result = run_attempt(shell_target(tmp_path, [sys.executable, os.fspath(agent)]))

    assert isinstance(result, InfraFailure)
    assert result.exit_code == -signal.SIGKILL


def test_stdout_over_the_limit_is_a_protocol_violation(tmp_path: Path) -> None:
    agent = write_agent(tmp_path, "import sys; sys.stdout.write('x' * 100_000); sys.stdout.flush()")
    config = ShellTargetConfig(kind="shell", command=[sys.executable, os.fspath(agent)])

    result = run_attempt(ShellTarget(config, tmp_path, stdout_limit=1000))

    assert isinstance(result, ProtocolViolation)
    assert "exceeds 1000 bytes" in result.detail


def test_stderr_tail_is_kept_for_diagnostics(tmp_path: Path) -> None:
    agent = write_agent(
        tmp_path,
        "import sys; sys.stdin.read(); sys.stderr.write('a' * 10_000 + 'END'); sys.exit(1)",
    )
    target = shell_target(tmp_path, [sys.executable, os.fspath(agent)])

    async def scenario() -> str:
        await target.prepare()
        return (await target.attempt(request())).diagnostics

    diagnostics = asyncio.run(scenario())

    assert diagnostics.endswith("END")
    assert len(diagnostics) == 4096


def test_target_that_ignores_stdin_still_works(tmp_path: Path) -> None:
    agent = write_agent(tmp_path, 'print("{}")')

    result = run_attempt(shell_target(tmp_path, [sys.executable, os.fspath(agent)]))

    assert isinstance(result, Executed)


# ------------------------------------------------------------------ termination

SLOW_AGENT = """
import pathlib, subprocess, sys, time
grandchild = subprocess.Popen([sys.executable, "-c", (
    "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(60)"
)])
pathlib.Path(sys.argv[1]).write_text(f"{grandchild.pid}")
time.sleep(60)
"""


def test_timeout_terminates_the_whole_process_tree(tmp_path: Path) -> None:
    agent = write_agent(tmp_path, SLOW_AGENT)
    pid_file = tmp_path / "grandchild.pid"
    config = ShellTargetConfig(
        kind="shell", command=[sys.executable, os.fspath(agent), os.fspath(pid_file)]
    )
    target = ShellTarget(config, tmp_path, kill_grace_s=0.3)

    async def scenario() -> None:
        await target.prepare()
        async with asyncio.timeout(1.5):
            await target.attempt(request())

    with pytest.raises(TimeoutError):
        asyncio.run(scenario())

    grandchild = int(pid_file.read_text())
    assert wait_dead(grandchild), "the grandchild that ignores SIGTERM must be killed"


def test_descendants_left_after_success_are_terminated(tmp_path: Path) -> None:
    agent = write_agent(
        tmp_path,
        """
        import json, pathlib, subprocess, sys
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        pathlib.Path(sys.argv[1]).write_text(f"{child.pid}")
        sys.stdin.read()
        print(json.dumps({"output": "done"}))
        """,
    )
    pid_file = tmp_path / "child.pid"
    target = shell_target(tmp_path, [sys.executable, os.fspath(agent), os.fspath(pid_file)])

    result = run_attempt(target)

    assert isinstance(result, Executed)
    assert wait_dead(int(pid_file.read_text()))


def test_outcome_json_is_parsed_from_stdout(tmp_path: Path) -> None:
    outcome = {"output": {"text": "ok"}, "usage": {"input_tokens": 10}, "measurements": {"x": 1}}
    agent = write_agent(tmp_path, f"import sys; sys.stdin.read(); print({json.dumps(outcome)!r})")

    result = run_attempt(shell_target(tmp_path, [sys.executable, os.fspath(agent)]))

    assert isinstance(result, Executed)
    assert result.outcome.usage.input_tokens == 10
    assert result.outcome.usage.output_tokens is None
    assert result.outcome.measurements == {"x": 1}


TRACE_AGENT = """
import json, os, sys
request = json.load(sys.stdin)
print(json.dumps({"output": {"traceparent": os.environ.get("TRACEPARENT"),
                             "sent": request["trace_context"]["traceparent"]}}))
"""


def test_traceparent_in_the_environment_matches_the_request(tmp_path: Path) -> None:
    write_agent(tmp_path, TRACE_AGENT)
    target = shell_target(
        tmp_path, [sys.executable, "agent.py"], env={"TRACEPARENT": "fixed-by-config"}
    )
    req = request().model_copy(update={"trace_context": RunTrace.start({}).new_context()})

    result = run_attempt(target, req)

    assert isinstance(result, Executed)
    assert isinstance(result.outcome.output, dict)
    assert result.outcome.output["traceparent"] == result.outcome.output["sent"]
    assert req.trace_context is not None
    assert result.outcome.output["sent"] == req.trace_context.traceparent


def test_symlinked_command_is_not_resolved(tmp_path: Path) -> None:
    # A venv's `python` is a symlink to the base interpreter, and Python finds its venv from the
    # path it was invoked by: following the link would run the target outside its venv.
    script = tmp_path / "real.sh"
    script.write_text(
        '#!/bin/sh\ncat > /dev/null\nprintf \'{"output": "%s"}\' "$0"\n', encoding="utf-8"
    )
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    link = tmp_path / "bin" / "agent"
    link.parent.mkdir()
    link.symlink_to(script)

    result = run_attempt(shell_target(tmp_path, ["bin/agent"]))

    assert isinstance(result, Executed)
    assert result.outcome.output == str(tmp_path / "bin" / "agent")
