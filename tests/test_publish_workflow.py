"""Validate the PyPI Trusted Publishing workflow and its least-privilege pins."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "publish-pypi.yml"
SHA_PIN = re.compile(r"^[\w.-]+/[\w.-]+(?:/[\w.-]+)*@[0-9a-f]{40}$")


def _lines() -> list[str]:
    assert WORKFLOW.is_file(), f"missing workflow: {WORKFLOW}"
    return WORKFLOW.read_text(encoding="utf-8").splitlines()


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _direct_map(lines: list[str], indent: int) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for line in lines:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if _indent(line) == indent:
            key, separator, value = line.strip().partition(":")
            assert separator, line
            mapping[key.strip()] = value.strip()
    return mapping


def _block(lines: list[str], key: str, indent: int) -> list[str]:
    block: list[str] = []
    inside = False
    for line in lines:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if not inside:
            if _indent(line) == indent and line.strip().split(":", 1)[0].strip() == key:
                inside = True
            continue
        if _indent(line) <= indent:
            break
        block.append(line)
    return block


def _uses(lines: list[str]) -> list[str]:
    refs: list[str] = []
    for line in lines:
        if "uses:" not in line:
            continue
        ref = line.split("uses:", 1)[1].split("#", 1)[0].strip()
        refs.append(ref)
    return refs


def test_workflow_declares_empty_top_level_permissions() -> None:
    lines = _lines()
    assert _direct_map(lines, 0)["permissions"] == "{}", (
        "top-level permissions must stay empty so each job grants only what it needs"
    )


def test_publish_job_has_only_oidc_scope_and_pypi_environment() -> None:
    job = _block(_lines(), "publish-pypi", 2)
    keys = _direct_map(job, 4)
    assert keys["permissions"] == ""
    assert _direct_map(_block(job, "permissions", 4), 6) == {"id-token": "write"}
    assert keys["environment"] == ""
    environment = _direct_map(_block(job, "environment", 4), 6)
    assert environment == {"name": "pypi", "url": "https://pypi.org/p/xplico"}


def test_every_action_is_pinned_to_a_full_commit_sha() -> None:
    refs = _uses(_lines())
    assert refs, "workflow must call actions"
    for ref in refs:
        assert SHA_PIN.fullmatch(ref), f"action must be pinned to a 40-char commit SHA: {ref}"


def test_publish_job_uses_pypa_trusted_publishing_action() -> None:
    job = _block(_lines(), "publish-pypi", 2)
    assert any(ref.startswith("pypa/gh-action-pypi-publish@") for ref in _uses(job)), (
        "publish-pypi must publish through pypa/gh-action-pypi-publish"
    )
