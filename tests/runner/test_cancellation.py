"""Cancelling a run terminates every target process and its descendants (design D2, D4)."""

import asyncio
import os
import sys
import textwrap
from pathlib import Path

import pytest

from magistrate.runner.execute import run_suite
from tests.runner.helpers import make_cases, make_suite
from tests.runner.test_shell_target import wait_dead

AGENT = """
import json, os, pathlib, subprocess, sys, time
request = json.load(sys.stdin)
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
pathlib.Path(sys.argv[1], request["case"]["id"]).write_text(f"{child.pid} {os.getpid()}")
time.sleep(60)
"""


def test_interruption_terminates_processes_and_returns_no_artifact(tmp_path: Path) -> None:
    agent = tmp_path / "agent.py"
    agent.write_text(textwrap.dedent(AGENT), encoding="utf-8")
    pids_dir = tmp_path / "pids"
    pids_dir.mkdir()
    suite = make_suite(
        make_cases(8),
        root=tmp_path,
        target={
            "kind": "shell",
            "command": [sys.executable, os.fspath(agent), os.fspath(pids_dir)],
        },
        run={"concurrency": 5, "timeout_s": 120},
    )

    async def scenario() -> None:
        task = asyncio.create_task(run_suite(suite))
        async with asyncio.timeout(20):
            # The pid files are written by other processes: no event to wait on.
            while len(list(pids_dir.iterdir())) < 5:  # noqa: ASYNC110
                await asyncio.sleep(0.02)
        task.cancel()
        await task

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(scenario())

    started = list(pids_dir.iterdir())
    assert len(started) == 5, "no new pair starts after the cancellation"
    for pid_file in started:
        for pid in map(int, pid_file.read_text().split()):
            assert wait_dead(pid), f"process {pid} survived the cancellation"
