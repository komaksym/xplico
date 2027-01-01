"""`xplico --version` reports the package version from source."""

from __future__ import annotations

import subprocess
import sys

import xplico


def test_cli_version_flag_exits_zero_and_prints_version() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "xplico.cli", "--version"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == f"xplico {xplico.__version__}\n"
    assert result.stderr == ""


def test_python_m_xplico_help_exits_zero() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "xplico", "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "usage: xplico" in result.stdout
