"""Skill install (claude/codex) and doctor output. Writes only under tmp_path."""

from __future__ import annotations

import io
import subprocess
import sys
from pathlib import Path

import pytest

from xplico import cli
from xplico.explainer import doctor

SENTINEL_TOKEN = "ghp_TESTSENTINEL9x8y7z"


def test_installed_skill_reports_the_three_product_outputs(tmp_path: Path) -> None:
    installed = subprocess.run(
        [
            sys.executable,
            "-m",
            "xplico.cli",
            "skill",
            "install",
            "claude",
            "--dest",
            str(tmp_path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert installed.returncode == 0, installed.stderr
    text = (tmp_path / "xplico-explain/SKILL.md").read_text()
    handoff = text.split("## 9.", 1)[1]
    for name in ("video.mp4", "page.html", "infographic.png"):
        assert name in handoff, name
    for name in ("map.html", "doc.html", "card.png", "comment.md"):
        assert name not in handoff, name


def _install(*argv: str) -> int:
    return cli.main(["skill", "install", *argv])


def test_skill_print_matches_installed_claude_skill(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _install("claude", "--dest", str(tmp_path)) == 0
    capsys.readouterr()

    assert cli.main(["skill", "print"]) == 0

    captured = capsys.readouterr()
    installed = tmp_path / "xplico-explain" / "SKILL.md"
    assert captured.err == ""
    assert captured.out == installed.read_text()


def test_install_claude_reinstall_is_clean(tmp_path: Path) -> None:
    assert _install("claude", "--dest", str(tmp_path)) == 0
    assert _install("claude", "--dest", str(tmp_path)) == 0

    assert [p for p in (tmp_path / "xplico-explain").iterdir()] == [
        tmp_path / "xplico-explain" / "SKILL.md"
    ]


def test_install_codex_writes_agents_section(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _install("codex", "--dest", str(tmp_path)) == 0

    written = tmp_path / "AGENTS.md"
    assert written.is_file()
    text = written.read_text()
    assert "xplico-explain" in text
    assert "xplico board check" in text
    assert str(written) in capsys.readouterr().out


def test_install_codex_preserves_existing_file_and_stays_idempotent(tmp_path: Path) -> None:
    agents = tmp_path / "AGENTS.md"
    agents.write_text("# My project\n\nNotes.\n")

    assert _install("codex", "--dest", str(tmp_path)) == 0
    assert _install("codex", "--dest", str(tmp_path)) == 0

    text = agents.read_text()
    assert text.startswith("# My project\n\nNotes.\n")
    assert text.count("xplico-explain:start") == 1
    assert text.count("xplico-explain:end") == 1


def test_install_without_dest_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))

    assert _install("claude") == 2
    assert not (tmp_path / ".claude").exists()
    assert list(tmp_path.iterdir()) == []


def test_install_rejects_unknown_agent() -> None:
    with pytest.raises(SystemExit):
        _install("cursor", "--dest", ".")


def test_doctor_never_prints_the_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GITHUB_TOKEN", SENTINEL_TOKEN)
    report = doctor.report()

    assert SENTINEL_TOKEN not in report
    assert "GITHUB_TOKEN set" in report

    monkeypatch.delenv("GITHUB_TOKEN")
    assert "GITHUB_TOKEN unset" in doctor.report()


def test_doctor_command_exits_zero(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["doctor"]) == 0
    assert "GITHUB_TOKEN" in capsys.readouterr().out
