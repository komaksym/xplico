"""Keep the public retention policy, ignore rules, and tracked files in sync."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path, PurePosixPath, PureWindowsPath

import pytest

ROOT = Path(__file__).resolve().parents[1]
POLICY = ROOT / "docs/HYGIENE-RETENTION.md"
PUBLISH = ROOT / "docs/launch/PUBLISH.md"
PROVENANCE = ROOT / "docs/PROVENANCE.md"

TRACKED_INTERNAL_DOCS = {
    "docs/internal/CONTEXT.md",
    "docs/internal/PLANS.md",
    "docs/internal/START-HERE.md",
    "docs/internal/reports/AI code comprehension Reddit and X.md",
    "docs/internal/reports/AI code comprehension last three months.md",
    "docs/internal/reports/AI code comprehension pain points.md",
    "docs/internal/reports/PR explainer video rendering bakeoff plan.md",
    "docs/internal/reports/PR explainer video rendering bakeoff results.md",
    "docs/internal/reports/PR explainer video rendering options.md",
}
HOME_PATH = re.compile(r"(?<![\w.])/(?:Users|home)/[A-Za-z0-9._-]+")
TRACKED_HOME_PATH_EXCEPTIONS = {
    ".github/workflows/pr.yml",
}
LINK = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)\)")
SHA256 = re.compile(r"[0-9a-f]{64}")


def _git(*args: str) -> list[str]:
    output = subprocess.check_output(["git", "-C", str(ROOT), *args])
    return [item for item in output.decode().split("\0") if item]


def _repo_files(*pathspec: str) -> list[str]:
    listed = _git("ls-files", "-z", "--", *pathspec) if pathspec else _git("ls-files", "-z")
    if listed:
        return listed
    # verify-release.sh copies tracked files into a fresh empty-index checkout.
    args = ["ls-files", "-z", "--others", "--exclude-standard"]
    if pathspec:
        args += ["--", *pathspec]
    return _git(*args)


def _tracked_text() -> dict[str, str]:
    texts = {}
    for name in _repo_files():
        data = (ROOT / name).read_bytes()
        if b"\0" not in data:
            texts[name] = data.decode("utf-8", "replace")
    return texts


def test_retention_policy_keeps_codex_pr_infographics_untracked() -> None:
    policy = POLICY.read_text(encoding="utf-8")
    assert ".codex-pr-infographics" in policy
    tracked = set(_repo_files(".codex-pr-infographics"))
    assert tracked == set()

    tracked_and_ignored = _git(
        "ls-files", "-ci", "--exclude-standard", "--", ".codex-pr-infographics"
    )
    assert tracked_and_ignored == []
    for new_path in (
        ".codex-pr-infographics/new.png",
        ".codex-pr-infographics/explainer-provenance/new.png",
        ".codex-pr-infographics/source-recovery-r4/infographic.png",
    ):
        ignored = subprocess.run(
            ["git", "-C", str(ROOT), "check-ignore", "--no-index", new_path],
            capture_output=True,
            text=True,
        )
        assert ignored.returncode == 0, f"new PR visual must stay ignored: {new_path}"


def test_retention_policy_names_every_docs_internal_file() -> None:
    policy = POLICY.read_text(encoding="utf-8")
    tracked = set(_repo_files("docs/internal"))
    assert tracked == TRACKED_INTERNAL_DOCS
    for path in sorted(tracked):
        assert path in policy, f"retention policy must name {path}"


def test_published_text_has_no_unlisted_home_paths() -> None:
    policy = POLICY.read_text(encoding="utf-8")
    assert not HOME_PATH.search(policy)
    assert not HOME_PATH.search(PUBLISH.read_text(encoding="utf-8"))

    actual = {name for name, text in _tracked_text().items() if HOME_PATH.search(text)}
    assert actual == TRACKED_HOME_PATH_EXCEPTIONS
    for path in sorted(actual):
        assert path in policy, f"retention policy must name retained path exception {path}"


def _assert_relative_source(source: str) -> None:
    assert source, "source path must not be empty"
    posix = PurePosixPath(source)
    windows = PureWindowsPath(source)
    assert not source.startswith(("/", "\\")), source
    assert not posix.is_absolute() and not windows.is_absolute(), source
    assert not windows.drive and not windows.anchor, source
    assert ".." not in posix.parts and ".." not in windows.parts, source


@pytest.mark.parametrize(
    "source",
    [
        "/absolute/path",
        "C:/repo/file.md",
        "C:\\repo\\file.md",
        "\\\\server\\share\\file.md",
        "../escape.md",
        "a/../../escape.md",
        "a\\..\\escape.md",
    ],
)
def test_provenance_guard_rejects_non_relative_sources(source: str) -> None:
    with pytest.raises(AssertionError):
        _assert_relative_source(source)


def test_provenance_hashes_and_source_paths() -> None:
    text = PROVENANCE.read_text(encoding="utf-8")
    assert not HOME_PATH.search(text)
    section = text.split("## Vendored code", 1)[0]
    rows = []
    for line in section.splitlines():
        if not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if len(cells) == 3 and SHA256.fullmatch(cells[2]):
            rows.append((cells[0], cells[1], cells[2]))
    assert len(rows) == 8
    for local, source, expected in rows:
        _assert_relative_source(source)
        assert not HOME_PATH.search(source), source
        target = ROOT / local
        assert target.is_file(), local
        current = hashlib.sha256(target.read_bytes()).hexdigest()
        if local == "docs/internal/CONTEXT.md":
            assert expected == "fabc58e409241691caa02cca11a0679d36c571d0199e573a40860bcf080c55c3"
            assert current != expected
            assert "extended" in text.lower()
        else:
            assert current == expected, local

    data = json.loads(
        (ROOT / "docs/media/pr-graphics/pr-gate/provenance.json").read_text(encoding="utf-8")
    )
    _assert_relative_source(data["source"])
    assert not HOME_PATH.search(data["source"])
    image = ROOT / "docs/media/pr-graphics/pr-gate/infographic.png"
    assert hashlib.sha256(image.read_bytes()).hexdigest() == data["image_sha256"]
    assert (ROOT / "docs/media/pr-graphics/pr-gate/prompts/infographic.md").is_file()


def test_provenance_media_hashes_match_files() -> None:
    for path in sorted(ROOT.glob("docs/**/provenance.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        if "prompt_sha256" not in data:
            continue
        rel = path.relative_to(ROOT).as_posix()
        prompt = path.parent / data.get("prompt_path", "prompts/infographic.md")
        assert hashlib.sha256(prompt.read_bytes()).hexdigest() == data["prompt_sha256"], rel
        image = path.parent / "infographic.png"
        assert hashlib.sha256(image.read_bytes()).hexdigest() == data["image_sha256"], rel


def test_release_docs_links_resolve_locally() -> None:
    for doc in (POLICY, PUBLISH):
        text = doc.read_text(encoding="utf-8")
        for target in LINK.findall(text):
            if target.startswith(("http://", "https://", "mailto:", "#")):
                continue
            relative = target.split("#", 1)[0].split("?", 1)[0]
            assert (doc.parent / relative).exists(), f"{doc.name}: {target}"
