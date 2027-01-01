from __future__ import annotations

from pathlib import Path

import pytest

from xplico.brief import Delta, build_brief, kind_of, sensitive_rule
from xplico.capture import capture_bundle
from xplico.changemap import ChangeMap, Symbol, build_change_map
from xplico.fixture_source import FixtureSource, build_source
from xplico.gitutil import list_paths
from xplico.identity import to_jsonable
from xplico.model import PrRef
from xplico.presentation.card import look_first, untested
from xplico.presentation.comment import render_comment
from xplico.scenarios import FILE
from xplico.snapshot import build_snapshot
from xplico.verification import EligibilityPolicy

from conftest import FakeClock


def _map_of(source: FixtureSource, ref: PrRef) -> ChangeMap:
    repo = source.repo_path(ref)
    bundle = capture_bundle(source, ref, FakeClock())
    acquisition = build_snapshot(bundle, source.label, False, repo, EligibilityPolicy())
    comparison = acquisition.snapshot.comparison
    known = frozenset(list_paths(repo, comparison.merge_base_sha)) | frozenset(
        list_paths(repo, comparison.head_sha)
    )
    return build_change_map(acquisition, repo, build_brief(acquisition, known))


def custom_map(tmp_path: Path, base: dict[str, bytes], head: dict[str, bytes]) -> ChangeMap:
    meta: dict[str, object] = {
        "title": "Custom",
        "body": "",
        "author": "someone",
        "labels": [],
        "draft": False,
        "agent_authored": False,
    }
    source, ref = build_source(
        tmp_path / "custom.git",
        {path: (FILE, data) for path, data in base.items()},
        {path: (FILE, data) for path, data in head.items()},
        meta,
        lambda *_: [],
        {},
        None,
    )
    return _map_of(source, ref)


def by_id(change: ChangeMap) -> dict[str, Symbol]:
    return {symbol.id: symbol for symbol in change.symbols}


def test_unsupported_language_reports_limits_instead_of_no_changes(tmp_path: Path) -> None:
    change = custom_map(
        tmp_path,
        {"main.go": b"package main\nfunc run() { old() }\n"},
        {"main.go": b"package main\nfunc run() { next() }\n"},
    )
    data = to_jsonable(change)
    text = render_comment(data)

    assert "No code symbols changed" not in text
    assert "unsupported" in text.lower()
    assert "main.go" in text
    assert "```mermaid" not in text
    assert (change.files[0].added, change.files[0].removed) == (1, 1)
    board = {"scenes": [{"type": "diff", "file": "main.go", "lines": ["2"]}]}
    entries = look_first(data, board=board)
    assert entries and entries[0].name == "file-level change"


def test_large_browser_test_file_is_reported_as_uninspected() -> None:
    assert kind_of(Delta("src/e2e/puppeteer/__tests__/commandCenter.ts", True, 5, 1)) == "opaque"


@pytest.mark.parametrize("path", [".puppeteer/keyboard.ts", "e2e/keyboard.ts"])
def test_browser_test_roots_count_as_test_files(path: str) -> None:
    assert kind_of(Delta(path, False, 1, 0)) == "test"


@pytest.mark.parametrize("path", ["yarn.lock", ".yarn/patches/react.patch", "uv.lock"])
def test_dependency_locks_and_patches_need_review(path: str) -> None:
    assert sensitive_rule(path) is not None


def test_large_text_files_keep_exact_line_counts(tmp_path: Path) -> None:
    unchanged = b"same long documentation line\n" * 2500
    change = custom_map(
        tmp_path,
        {"README.md": unchanged + b"old ending\n"},
        {"README.md": unchanged + b"new ending\nsecond ending\n"},
    )
    file = change.files[0]

    assert (file.added, file.removed) == (2, 1)
    assert file.symbols == ()


def test_line_counts_include_content_that_looks_like_diff_headers(tmp_path: Path) -> None:
    change = custom_map(tmp_path, {}, {"README.md": b"++ heading\n-- heading\n"})
    assert (change.files[0].added, change.files[0].removed) == (2, 0)


def test_repeated_decorator_does_not_make_unchanged_function_modified(tmp_path: Path) -> None:
    prefix = b"# retained context\n" * 210
    base = prefix + b"@pytest.mark.asyncio\nasync def existing():\n    return 1\n"
    head = (
        prefix
        + b"@pytest.mark.asyncio\nasync def inserted():\n    return existing()\n\n\n"
        + base[len(prefix) :]
    )
    symbols = by_id(custom_map(tmp_path, {"tests/test_m.py": base}, {"tests/test_m.py": head}))

    assert symbols["tests/test_m.py::existing"].status == "context"
    assert (
        symbols["tests/test_m.py::existing"].added,
        symbols["tests/test_m.py::existing"].removed,
    ) == (0, 0)
    assert symbols["tests/test_m.py::inserted"].status == "added"


def test_removed_test_call_is_not_live_test_evidence() -> None:
    data = {
        "brief": {"files": [{"path": "tests/test_m.py", "kind": "test"}]},
        "symbols": [
            {"id": "m.py::run", "qualname": "run", "path": "m.py", "status": "modified"},
            {
                "id": "tests/test_m.py::test_run",
                "qualname": "test_run",
                "path": "tests/test_m.py",
                "status": "deleted",
            },
        ],
        "edges": [
            {"source": "tests/test_m.py::test_run", "target": "m.py::run", "status": "removed"}
        ],
    }
    assert [entry.id for entry in untested(data)] == ["m.py::run"]
    text = render_comment(data)
    assert "Not covered by tests" not in text
    assert "coverage" in text.lower()
