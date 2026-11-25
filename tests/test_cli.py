"""Behaviour of the `magistrate` command-line entry point."""

import shutil
import subprocess
from importlib.metadata import version

from typer.testing import CliRunner

from magistrate.cli import app

runner = CliRunner()


def test_help_shows_name_description_and_options() -> None:
    result = runner.invoke(app, ["--help"])

    assert result.exit_code == 0
    assert "magistrate" in result.output
    assert "Eval and regression CI for AI agents." in result.output
    assert "--version" in result.output
    assert "--help" in result.output


def test_no_arguments_shows_the_same_help() -> None:
    result = runner.invoke(app, [])
    help_result = runner.invoke(app, ["--help"])

    # Click exits with 2 when a group with no_args_is_help runs without a command: nothing ran.
    assert result.exit_code == 2
    assert result.output.rstrip() == help_result.output.rstrip()


def test_version_shows_core_and_contracts_versions() -> None:
    result = runner.invoke(app, ["--version"])

    assert result.exit_code == 0
    assert f"magistrate {version('magistrate')}" in result.output
    assert f"magistrate-contracts {version('magistrate-contracts')}" in result.output


def test_unknown_option_is_a_usage_error() -> None:
    result = runner.invoke(app, ["--nao-existe"])

    assert result.exit_code == 2
    assert "--nao-existe" in result.stderr


def test_installed_entry_point_runs() -> None:
    executable = shutil.which("magistrate")
    assert executable is not None, "the `magistrate` script is not installed in this environment"

    completed = subprocess.run(  # noqa: S603 - fixed, trusted arguments
        [executable, "--help"], capture_output=True, text=True, check=False
    )

    assert completed.returncode == 0, completed.stderr
    assert "Usage:" in completed.stdout
