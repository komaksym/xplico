"""Isometric review poster: slab planning, minimal brief, DOM contract, and OCR gate."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from xplico.explainer.review import review
from xplico.presentation import review_graphic
from xplico.presentation.infographic import InfographicBrief, gate


def _file(
    path: str,
    kind: str,
    added: int,
    removed: int,
    *lines: int,
    sensitive: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    hunks = [
        {
            "old_start": lines[0] if lines else 1,
            "new_start": lines[0] if lines else 1,
            "lines": [
                {"op": "+", "old": None, "new": number, "text": f"line {number}"}
                for number in lines
            ],
        }
    ]
    file = {
        "path": path,
        "kind": kind,
        "status": "modified",
        "added": added,
        "removed": removed,
        "hunks": hunks,
    }
    brief = {"path": path, "kind": kind, "added": added, "removed": removed}
    if sensitive:
        brief["sensitive"] = sensitive
    return file, brief


def _map(files: list[tuple[dict[str, Any], dict[str, Any]]]) -> dict[str, Any]:
    return {
        "pr": "acme/widget#7",
        "title": "Change a widget",
        "author": "ann",
        "base_sha": "1" * 40,
        "head_sha": "2" * 40,
        "files": [file for file, _ in files],
        "symbols": [],
        "edges": [],
        "brief": {"files": [brief for _, brief in files]},
    }


def _groups(groups: list[tuple[str, str]], arrows: list[tuple[str, str]]) -> dict[str, Any]:
    ids = {title: f"g{index}" for index, (title, _) in enumerate(groups)}
    return {
        "type": "groups",
        "groups": [
            {
                "id": ids[title],
                "title": title,
                "sub": sub,
                "items": [{"id": ids[title] + "_item", "text": sub}],
            }
            for title, sub in groups
        ],
        "cues": [
            {"do": "arrow", "from": ids[first], "to": ids[second]} for first, second in arrows
        ],
    }


def _uv_inputs() -> tuple[dict[str, Any], dict[str, Any]]:
    files = [
        _file("Cargo.lock", "generated", 2, 0, sensitive="dependency lockfile"),
        _file("crates/uv-fs/src/link.rs", "code", 224, 25, 212),
        _file("crates/uv-install-wheel/src/linker.rs", "code", 1, 0, 291),
        _file(
            "crates/uv-install-wheel/Cargo.toml",
            "config",
            1,
            1,
            24,
            sensitive="dependency manifest",
        ),
        _file("crates/uv-fs/Cargo.toml", "config", 3, 0, 61, sensitive="dependency manifest"),
        _file("crates/uv-threads/src/lib.rs", "code", 11, 2, 58),
    ]
    m = _map(files)
    titles = [
        ("Wheel install", "Parallel flag sets link_dir"),
        ("Split subtrees", "Queue new first-level dirs"),
        ("Rayon workers", "Share siblings in one scope"),
    ]
    scene1 = _groups(
        titles,
        [("Wheel install", "Split subtrees"), ("Split subtrees", "Rayon workers")],
    )
    scene1["review_question"] = "Do workers link fresh subdirectories in parallel?"
    scene1["cite"] = [{"line": "crates/uv-fs/src/link.rs:212", "match": "parallel"}]
    board = {
        "scenes": [
            {"type": "title", "say": ["Installs split into parallel subtree links."]},
            scene1,
            {
                "type": "list",
                "review_question": "Does uv-install-wheel opt into parallel traversal?",
                "items": [
                    {
                        "text": ".with_parallel_traversal()",
                        "cite": "crates/uv-install-wheel/src/linker.rs:291",
                    },
                    {
                        "text": 'features = ["rayon"]',
                        "cite": "crates/uv-install-wheel/Cargo.toml:24",
                    },
                    {
                        "text": 'rayon = ["dep:rayon", "dep:uv-threads"]',
                        "cite": "crates/uv-fs/Cargo.toml:61",
                    },
                ],
            },
            {
                "type": "list",
                "review_question": "When does Rayon link subtrees in parallel?",
                "items": [{"text": "RAYON_INIT", "cite": "crates/uv-threads/src/lib.rs:58"}],
            },
            {"type": "outro", "l1": "Wheel subdirectories link in parallel."},
        ]
    }
    return m, board


def _flask_inputs() -> tuple[dict[str, Any], dict[str, Any]]:
    files = [
        _file(".github/workflows/tests.yaml", "config", 1, 2, 30, sensitive="CI workflow"),
        _file("pyproject.toml", "config", 4, 10, 22, sensitive="dependency manifest"),
        _file("tests/test_appctx.py", "test", 11, 17, 247),
        _file("tests/test_json_tag.py", "test", 2, 2, 24),
        _file("docs/installation.rst", "docs", 1, 1, 8),
        _file("uv.lock", "opaque", 40, 389, sensitive="dependency lockfile"),
    ]
    m = _map(files)
    scene1 = _groups(
        [
            ("Python 3.10", "CI and metadata allow 3.10"),
            ("Python 3.11", "CI and metadata require 3.11"),
            ("Simplified code", "Compatibility branches disappear"),
        ],
        [("Python 3.10", "Python 3.11"), ("Python 3.11", "Simplified code")],
    )
    scene1["groups"][0].update({"id": "before", "tone": "problem"})
    scene1["groups"][1].update({"id": "after", "tone": "change"})
    scene1["groups"][2].update({"id": "proof", "tone": "proof"})
    scene1["cues"] = [
        {"do": "arrow", "from": "before", "to": "after", "label": "Raise floor", "tone": "change"},
        {"do": "arrow", "from": "after", "to": "proof", "label": "Drop branches", "tone": "proof"},
    ]
    scene1["review_question"] = "Does Flask still support Python 3.10?"
    scene1["cite"] = [
        {"line": "pyproject.toml:22", "match": "requires-python"},
        {"line": ".github/workflows/tests.yaml:30", "match": "python"},
    ]
    board = {
        "scenes": [
            {"type": "title", "say": ["Python 3.11 becomes the floor."]},
            scene1,
            {
                "type": "list",
                "review_question": "Do tests now expect ExceptionGroup and UTC directly?",
                "items": [
                    {
                        "text": "with pytest.raises(ExceptionGroup",
                        "cite": "tests/test_appctx.py:247",
                    },
                    {"text": "datetime.now(tz=UTC)", "cite": "tests/test_json_tag.py:24"},
                    {
                        "text": "Flask supports Python 3.11 and newer",
                        "cite": "docs/installation.rst:8",
                    },
                ],
            },
            {"type": "outro", "l1": "Flask now requires Python 3.11."},
        ]
    }
    return m, board


def _chain_board(titles: list[str]) -> tuple[dict[str, Any], dict[str, Any]]:
    files = [_file("src/core.py", "code", 4, 1, 10)]
    m = _map(files)
    m["title"] = "Change layers flow"
    scene = _groups(
        [(title, f"Detail for {title}") for title in titles],
        [(titles[index], titles[index + 1]) for index in range(len(titles) - 1)],
    )
    board = {"scenes": [scene]}
    return m, board


def _layers(count: int) -> list[str]:
    titles = [
        "Entry Parser",
        "Route Branches",
        "Compute Kernel",
        "Guard Policy",
        "Storage Cache",
        "Test Verification",
        "Docs Summary",
        "Metric Board",
    ]
    return titles[:count]


def _word_count(info: InfographicBrief) -> int:
    return sum(len(line.text.split()) for line in info.lines)


def test_uv_brief_is_minimal_isometric_and_omits_prose_evidence() -> None:
    m, board = _uv_inputs()
    info = review_graphic.brief(m, board, review(board, m))
    roles = [line.role for line in info.lines]
    assert roles == ["headline", "node", "node", "node"]
    assert 2 <= len(info.lines) - 1 <= 6
    assert 2 <= len(info.title.split()) <= 5
    assert _word_count(info) <= 36
    for line in info.lines:
        assert 2 <= len(line.text.split()) <= 5, line.text
    text = "\n".join(line.text for line in info.lines)
    assert "link.rs" not in text and "link.rs:212" not in text
    assert "Cargo.lock" not in text
    assert "Inspect dependency lockfile" not in text
    assert "Parallel flag sets link_dir" not in text
    assert "changed files" not in text and "lines added" not in text
    slabs = review_graphic.plan_slabs(m, board)
    assert [slab.label for slab in slabs] == ["Wheel Install", "Split Subtrees", "Rayon Workers"]
    assert [(r.source, r.target) for r in info.relations] == [
        ("Wheel Install", "Split Subtrees"),
        ("Split Subtrees", "Rayon Workers"),
    ]
    for slab in slabs:
        assert slab.tone in {"mint", "lavender", "sky", "rose", "amber"}
        assert slab.icon_role in review_graphic.ICON_ROLES


def test_flask_comparison_renders_two_isometric_groups_and_passes_ocr(tmp_path: Path) -> None:
    m, board = _flask_inputs()
    info = review_graphic.brief(m, board, review(board, m))
    assert info.layout == "binary-comparison"
    assert [line.role for line in info.lines] == ["headline", "node", "node", "node"]
    assert _word_count(info) <= 36
    slabs = review_graphic.plan_slabs(m, board)
    assert [slab.label for slab in slabs] == ["Python 3.10", "Python 3.11", "Simplified Code"]
    assert [slab.tone for slab in slabs] == ["rose", "mint", "amber"]
    assert [(r.source, r.target) for r in info.relations] == [("Python 3.10", "Python 3.11")]
    html = review_graphic.render_html(info)
    assert "data-graphic" in html
    assert html.count("data-slab ") == 3
    assert html.count("data-callout") == 3
    assert "compare-card" not in html and "compare-strip" not in html
    assert "<code>" not in html
    png = tmp_path / "flask-poster.png"
    review_graphic.draw(info, png)
    assert png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    decision = gate(png, info)
    assert decision.verdict == "pass", (decision.missing, decision.invented)
    relations = decision.detail.get("relations") or []
    assert [(relation["from"], relation["to"]) for relation in relations] == [
        ("Python 3.10", "Python 3.11")
    ]
    assert all(relation["drawn"] for relation in relations), relations


def test_plan_slabs_splits_parallel_branch_components_and_passes_ocr(tmp_path: Path) -> None:
    m, board = _chain_board(["Entry Parser", "Async Wrapper", "Sync Wrapper", "Regression Test"])
    scene = board["scenes"][0]
    ids = {group["title"]: group["id"] for group in scene["groups"]}
    scene["cues"] = [
        {"do": "arrow", "from": ids["Entry Parser"], "to": ids["Async Wrapper"]},
        {"do": "arrow", "from": ids["Entry Parser"], "to": ids["Sync Wrapper"]},
        {"do": "arrow", "from": ids["Async Wrapper"], "to": ids["Regression Test"]},
    ]
    slabs = review_graphic.plan_slabs(m, board)
    assert len(slabs) == 3
    split = next(slab for slab in slabs if slab.children)
    assert split.children == ("Async Wrapper", "Sync Wrapper")
    assert 2 <= len(split.label.split()) <= 5
    assert "Async" in split.label and "Sync" in split.label
    info = review_graphic.brief(m, board, review(board, m))
    html = review_graphic.render_html(info)
    assert html.count(" data-split>") == 1
    assert html.count("data-split-child") == 2
    assert "data-split" in html and "Async Wrapper" in html and "Sync Wrapper" in html
    png = tmp_path / "split-poster.png"
    review_graphic.draw(info, png)
    decision = gate(png, info)
    assert decision.verdict == "pass", (decision.missing, decision.invented)
    assert all(relation["drawn"] for relation in decision.detail.get("relations", []))


@pytest.mark.parametrize("count", [2, 4, 6])
def test_layer_counts_render_isometric_stack_and_pass_ocr(count: int, tmp_path: Path) -> None:
    m, board = _chain_board(_layers(count))
    info = review_graphic.brief(m, board, review(board, m))
    slabs = review_graphic.plan_slabs(m, board)
    assert len(slabs) == count
    assert [line.role for line in info.lines] == ["headline"] + ["node"] * count
    assert len({line.text for line in info.lines if line.role == "node"}) == count
    assert _word_count(info) <= 36
    assert 2 <= len(info.title.split()) <= 5
    html = review_graphic.render_html(info)
    assert html.count("data-slab ") == count
    assert html.count("data-icon ") == count
    assert html.count("data-callout") == count
    assert html.count("data-leader=") == count
    png = tmp_path / f"layers-{count}.png"
    review_graphic.draw(info, png)
    decision = gate(png, info)
    assert decision.verdict == "pass", (decision.missing, decision.invented)
    assert all(relation["drawn"] for relation in decision.detail.get("relations", []))


def test_eight_layers_merge_adjacent_bands_into_six() -> None:
    m, board = _chain_board(_layers(8))
    slabs = review_graphic.plan_slabs(m, board)
    assert len(slabs) == 6
    assert len({slab.id for slab in slabs}) == 6
    assert all(2 <= len(slab.label.split()) <= 5 for slab in slabs)
    info = review_graphic.brief(m, board, review(board, m))
    assert len(info.lines) == 7
    assert _word_count(info) <= 36
    html = review_graphic.render_html(info)
    assert html.count("data-slab ") == 6


def test_small_pr_fallback_derives_two_to_four_slabs_from_roles_and_symbols(
    tmp_path: Path,
) -> None:
    files = [
        _file("src/cart.py", "code", 8, 2, 40),
        _file("tests/test_cart.py", "test", 4, 0, 12),
        _file("docs/cart.md", "docs", 2, 0, 5),
        _file("pyproject.toml", "config", 1, 1, 7),
        _file("uv.lock", "opaque", 9, 9, 1),
    ]
    m = _map(files)
    m["title"] = "Resolve cart totals"
    m["symbols"] = [
        {
            "id": "cart::resolve_total",
            "path": "src/cart.py",
            "qualname": "resolve_total",
            "status": "added",
            "kind": "function",
            "span": [1, 4],
            "base_span": None,
            "added": 4,
            "removed": 0,
            "hunks": [],
            "call_sites": [],
        }
    ]
    board = {
        "scenes": [
            {
                "type": "groups",
                "groups": [
                    {"id": "only", "title": "src/cart.py:40", "sub": "one group only", "items": []}
                ],
                "cues": [],
            }
        ]
    }
    slabs = review_graphic.plan_slabs(m, board)
    assert 2 <= len(slabs) <= 4
    assert all(2 <= len(slab.label.split()) <= 5 for slab in slabs)
    for slab in slabs:
        assert ":" not in slab.label and ".py" not in slab.label
        assert "+" not in slab.label and "changed files" not in slab.label
        assert slab.icon_role in review_graphic.ICON_ROLES
    info = review_graphic.brief(m, board, review(board, m))
    assert [line.role for line in info.lines] == ["headline"] + ["node"] * len(slabs)
    assert _word_count(info) <= 36
    png = tmp_path / "fallback-poster.png"
    review_graphic.draw(info, png)
    decision = gate(png, info)
    assert decision.verdict == "pass", (decision.missing, decision.invented)


def test_label_cleaning_strips_paths_extensions_stats_and_prose() -> None:
    m = _map([_file("src/a.py", "code", 4, 2, 10)])
    m["title"] = "src/a.py:12 +4 -2 Update the parser!"
    scene = {
        "type": "groups",
        "groups": [
            {
                "id": "g1",
                "title": "src/foo/bar.py:42 +12 -3 Parse request flow.",
                "sub": "noise",
                "items": [],
            },
            {
                "id": "g2",
                "title": "Adds retry loop for failed jobs",
                "sub": "prose sentence cleanup",
                "items": [],
            },
            {"id": "g3", "title": "Widget", "sub": "single word", "items": []},
        ],
        "cues": [
            {"do": "arrow", "from": "g1", "to": "g2"},
            {"do": "arrow", "from": "g2", "to": "g3"},
        ],
    }
    board = {"scenes": [scene]}
    slabs = review_graphic.plan_slabs(m, board)
    assert len(slabs) == 3
    labels = [slab.label for slab in slabs]
    assert all(2 <= len(label.split()) <= 5 for label in labels), labels
    joined = " ".join(labels)
    for banned in (".py", "bar", "42", "+12", "-3", ":"):
        assert banned not in joined, joined
    assert "Retry Loop for Failed Jobs" in labels
    assert "Widget Layer" in labels
    info = review_graphic.brief(m, board, review(board, m))
    assert "src" not in info.title and "py" not in info.title.lower()


def test_review_question_validation_remains_intact_without_render_cards() -> None:
    source: dict[str, Any] = {
        "title": "Retry jobs",
        "files": [
            {
                "path": "queue.py",
                "kind": "code",
                "hunks": [{"lines": [{"op": "+", "new": 11, "text": "retry()"}]}],
            },
            {
                "path": "test_queue.py",
                "kind": "test",
                "hunks": [{"lines": [{"op": "+", "new": 7, "text": "assert retry()"}]}],
            },
        ],
    }
    scene: dict[str, Any] = {
        "type": "groups",
        "groups": [
            {"id": "q", "title": "Queue", "sub": "Retries", "items": []},
            {"id": "w", "title": "Worker", "sub": "Runs", "items": []},
        ],
        "cues": [{"do": "arrow", "from": "q", "to": "w"}],
        "cite": [
            {"line": "queue.py:11", "match": "retry"},
            {"line": "test_queue.py:7", "match": "retry"},
        ],
    }
    board = {"scenes": [scene]}
    stops = review(board, source)
    for invalid in (None, "Verify queue.py", "Verify queue.py?", "retry?"):
        scene["review_question"] = invalid
        with pytest.raises(ValueError, match="review_question"):
            review_graphic.brief(source, board, stops)
    scene["review_question"] = "Do failed jobs retry?"
    info = review_graphic.brief(source, board, stops)
    assert [line.role for line in info.lines] == ["headline", "node", "node"]
    assert [line.text for line in info.lines] == ["Retry Jobs", "Queue Layer", "Worker Layer"]
    assert "queue.py" not in "\n".join(line.text for line in info.lines)


def test_missing_review_question_on_reached_source_scene_fails_with_scene_and_file() -> None:
    source: dict[str, Any] = {
        "title": "Retry jobs",
        "files": [
            {
                "path": "queue.py",
                "kind": "code",
                "hunks": [{"lines": [{"op": "+", "new": 11, "text": "retry()"}]}],
            }
        ],
    }
    scene = _groups([("Queue", "Retries"), ("Worker", "Runs")], [("Queue", "Worker")])
    scene["cite"] = [{"line": "queue.py:11", "match": "retry"}]
    board = {
        "scenes": [
            {"type": "title", "say": ["Workers retry queued jobs."]},
            scene,
            {"type": "outro", "l1": "Retries now recover."},
        ]
    }
    stops = review(board, source)
    assert [stop.scene for stop in stops.stops] == [1]
    with pytest.raises(
        ValueError,
        match=r"Scene 2 needs a review_question about observable behavior for queue\.py",
    ):
        review_graphic.brief(source, board, stops)
    scene["review_question"] = "Do failed jobs retry?"
    info = review_graphic.brief(source, board, stops)
    assert [line.role for line in info.lines] == ["headline", "node", "node"]


def test_unreached_scene_without_review_question_still_builds_brief() -> None:
    source: dict[str, Any] = {
        "title": "Retry jobs",
        "files": [
            {
                "path": "queue.py",
                "kind": "code",
                "hunks": [{"lines": [{"op": "+", "new": 11, "text": "retry()"}]}],
            }
        ],
    }
    scene = _groups([("Queue", "Holds jobs"), ("Worker", "Runs jobs")], [("Queue", "Worker")])
    scene["cite"] = [{"line": "queue.py:99", "match": "describe"}]
    board = {"scenes": [scene]}
    stops = review(board, source)
    assert stops.stops == ()
    info = review_graphic.brief(source, board, stops)
    assert [line.role for line in info.lines] == ["headline", "node", "node"]


def test_test_only_scene_without_review_question_still_builds_brief() -> None:
    source: dict[str, Any] = {
        "title": "Retry jobs",
        "files": [
            {
                "path": "test_queue.py",
                "kind": "test",
                "hunks": [{"lines": [{"op": "+", "new": 7, "text": "assert retry()"}]}],
            }
        ],
    }
    scene = _groups([("Queue", "Retries"), ("Worker", "Runs")], [("Queue", "Worker")])
    scene["cite"] = [{"line": "test_queue.py:7", "match": "retry"}]
    board = {"scenes": [scene]}
    stops = review(board, source)
    assert stops.stops == ()
    info = review_graphic.brief(source, board, stops)
    assert [line.role for line in info.lines] == ["headline", "node", "node"]


def test_flight_board_without_scene_review_questions_fails_brief() -> None:
    root = Path(__file__).resolve().parents[1]
    board = json.loads(
        (root / "docs" / "flight-tests" / "system-view-swarm-deploy-116" / "board.json").read_text()
    )
    source = json.loads(
        (root / "tests" / "data" / "trustworthiness" / "swarm-116" / "map.json").read_text()
    )
    stops = review(board, source)
    with pytest.raises(
        ValueError,
        match=(
            r"Scene 2 needs a review_question about observable behavior for "
            r"internal/modules/gitops/git/repository\.go"
        ),
    ):
        review_graphic.brief(source, board, stops)


def test_render_html_contains_bespoke_icons_palette_and_dot_grid() -> None:
    m, board = _chain_board(
        [
            "Parse Request",
            "Route Branches",
            "Guard Policy",
            "Storage Cache",
            "Regression Test",
            "Docs Guide",
        ]
    )
    info = review_graphic.brief(m, board, review(board, m))
    html = review_graphic.render_html(info)
    assert '<pattern id="dot-grid-pattern" width="24" height="24"' in html
    assert 'r="1.3"' in html and "#E3E8EE" in html
    assert "#FFFFFF" in html and "#0A2540" in html
    assert "left:72px; top:64px" in html
    assert "font:700 48px/1.10 var(--sans)" in html
    assert "max-width:540px" in html
    assert "text-wrap:balance" in html
    assert '<feGaussianBlur stdDeviation="16"/>' in html
    assert 'opacity="0.13"' in html
    callout_sides = [chunk.split('"', 1)[0] for chunk in html.split('class="callout ')[1:]]
    assert callout_sides == ["right", "left", "right", "left", "right", "left"]
    assert "Q " in html and "data-anchor=" in html and 'r="5.5"' in html
    assert 'stroke-dasharray="6 6"' in html
    assert 'marker-end="url(#flow-arrow)"' not in html
    assert html.count("data-icon ") == 6
    for role in ("parser", "router", "guard", "storage", "test", "docs"):
        assert f'data-icon-role="{role}"' in html
        assert 'stroke="#' in html
    assert "<text" not in html
    assert set(review_graphic._ICONS) == set(review_graphic.ICON_ROLES)
    for inner in review_graphic._ICONS.values():
        assert "<text" not in inner
        assert inner.count("<path") + inner.count("<circle") + inner.count("<rect") >= 2
    assert 'stroke-dasharray="7 7"' in html
    assert 'stroke="#CBD5E1"' in html
    for legacy in (
        'class="stats"',
        'class="ratio"',
        'class="review"',
        'class="evidence"',
        'class="chip"',
        "<footer",
        "coverage-bar",
        "Where to review",
        "changed files",
        "queue.py:",
    ):
        assert legacy not in html, legacy
    assert "http://" not in html.split("</style>", 1)[0]
    assert "https://" not in html.split("</style>", 1)[0]


def test_multi_scene_synthesis_skips_problem_scene_and_splits_distinct_backends() -> None:
    m = _map([_file("src/engine.py", "code", 10, 2, 12)])
    m["title"] = "[Model] Add Qwen4 MoE"
    board = {
        "scenes": [
            {
                "type": "groups",
                "groups": [
                    {"id": "p0", "tone": "blue", "title": "Base shipping", "sub": "input"},
                    {"id": "p1", "tone": "bad", "title": "Old total path", "sub": "bug"},
                    {"id": "p2", "tone": "bad", "title": "Wrong result", "sub": "bug"},
                ],
                "cues": [{"do": "arrow", "from": "p0", "to": "p1"}],
            },
            {
                "type": "groups",
                "groups": [
                    {"id": "a0", "tone": "change", "title": "Parse request", "sub": "tokens"},
                    {"id": "a1", "tone": "change", "title": "Render prompt", "sub": "render"},
                    {"id": "a2", "tone": "change", "title": "Mirror in Rust", "sub": "mirror"},
                ],
                "cues": [{"do": "arrow", "from": "a0", "to": "a1"}],
            },
            {
                "type": "groups",
                "groups": [
                    {"id": "b0", "tone": "change", "title": "MoE shared path", "sub": "moe"},
                    {"id": "b1", "tone": "change", "title": "HyperConnection", "sub": "combine"},
                    {"id": "b2", "tone": "change", "title": "Draft shapes", "sub": "buffers"},
                ],
                "cues": [{"do": "arrow", "from": "b0", "to": "b1"}],
            },
            {
                "type": "groups",
                "groups": [
                    {"id": "c0", "tone": "change", "title": "Block selection", "sub": "index"},
                    {"id": "c1", "tone": "change", "title": "NVFP4 PrimTS", "sub": "qat"},
                    {"id": "c2", "tone": "change", "title": "HiSparse path", "sub": "sparse"},
                ],
                "cues": [
                    {"do": "arrow", "from": "c0", "to": "c1"},
                    {"do": "arrow", "from": "c1", "to": "c2", "label": "distinct backends"},
                ],
            },
            {
                "type": "groups",
                "groups": [
                    {"id": "d0", "tone": "part", "title": "AMD QSA", "sub": "prefill"},
                    {"id": "d1", "tone": "change", "title": "GDN decode", "sub": "kernel"},
                    {"id": "d2", "tone": "part", "title": "Mamba plumbing", "sub": "state"},
                ],
                "cues": [{"do": "arrow", "from": "d0", "to": "d1"}],
            },
        ]
    }
    slabs = review_graphic.plan_slabs(m, board)
    assert len(slabs) == 4
    labels = [slab.label for slab in slabs]
    assert "Old Total Path" not in labels and "Wrong Result" not in labels
    assert "NVFP4 and HiSparse Paths" in labels
    split = next(slab for slab in slabs if slab.children)
    assert split.children == ("NVFP4 PrimTS", "HiSparse Path")
    assert split.icon_role == "compute"
    assert len({slab.tone for slab in slabs}) == 4


def test_headline_prefers_cleaner_board_title_and_avoids_guard_shield_misuse() -> None:
    m = _map([_file("admin.py", "code", 4, 0, 10)])
    m["title"] = (
        "Fixed #20151 -- Made ModelAdmin.get_deleted_objects() "
        "check delete permissions of unregistered models."
    )
    board = {
        "title": "Check delete permissions for unregistered admin models",
        "scenes": [
            {
                "type": "groups",
                "groups": [
                    {"id": "g0", "title": "Decorator check", "sub": "inspects view", "items": []},
                    {"id": "g1", "title": "Wrong result", "sub": "missing tax", "items": []},
                    {"id": "g2", "title": "Permission gate", "sub": "auth denied", "items": []},
                    {"id": "g3", "title": "Regression test", "sub": "asserts result", "items": []},
                ],
                "cues": [
                    {"do": "arrow", "from": "g0", "to": "g1"},
                    {"do": "arrow", "from": "g1", "to": "g2"},
                    {"do": "arrow", "from": "g2", "to": "g3"},
                ],
            }
        ],
    }
    info = review_graphic.brief(m, board, review(board, m))
    assert info.title == "Check Delete Permissions"
    roles = {
        slab.label: slab.icon_role for slab in info.graphic if isinstance(slab, review_graphic.Slab)
    }
    assert roles["Decorator Check"] != "guard"
    assert roles["Wrong Result"] != "guard"
    assert roles["Permission Gate"] == "guard"
    assert roles["Regression Test"] == "test"

    async_m = _map([_file("tx.py", "code", 4, 0, 10)])
    async_m["title"] = "Fixed #37382 -- Made @non_atomic_requests recognize async views."
    assert review_graphic._headline(async_m, {}) == "Non-Atomic Requests Recognize Async Views"
    ro_m = _map([_file("db.py", "code", 4, 0, 10)])
    ro_m["title"] = "Support read-only replicas"
    assert review_graphic._headline(ro_m, {}) == "Support Read-Only Replicas"


def test_domain_specific_icons_replace_compute_chip_for_non_hardware_layers() -> None:
    assert review_graphic._icon_role_for("Base Shipping", "Full pre-discount price") == "storage"
    assert review_graphic._icon_role_for("Taxed Total Saved", "Added to order total") == "ledger"
    assert review_graphic._icon_role_for("Plugin Total Fixed", "Taxed lines + shipping") == "plugin"
    assert review_graphic._icon_role_for("Checkout Test Totals", "Net/gross voucher test") == "test"
    assert review_graphic._icon_role_for("Parse Request", "Qwen4 protocol rules") == "parser"
    assert review_graphic._icon_role_for("MoE Shared Path", "Shared expert on one GPU") == "router"
    assert review_graphic._icon_role_for("NVFP4 and HiSparse Paths") == "compute"
    assert review_graphic._icon_role_for("GDN Decode", "PDL, prefetch, and split-V") == "compute"
    assert review_graphic._icon_role_for("Async and Sync Wrappers") == "wrapper"
    assert review_graphic._icon_role_for("Async Wrapper", "Awaits async view") == "wrapper"
    assert review_graphic._icon_role_for("Sync Wrapper", "Keeps sync path") == "wrapper"
    assert review_graphic._icon_role_for("Decorator Check", "Inspects each view") == "parser"

    m, board = _chain_board(
        [
            "Base Shipping",
            "Taxed Total Saved",
            "Plugin Total Fixed",
            "Checkout Test Totals",
        ]
    )
    info = review_graphic.brief(m, board, review(board, m))
    html = review_graphic.render_html(info)
    assert 'data-icon-role="ledger"' in html
    assert 'data-icon-role="plugin"' in html
    assert 'data-icon-role="compute"' not in html

    wrap_m, wrap_board = _chain_board(
        ["Decorator Check", "Async Wrapper", "Sync Wrapper", "Regression Test"]
    )
    wrap_scene = wrap_board["scenes"][0]
    wrap_ids = {group["title"]: group["id"] for group in wrap_scene["groups"]}
    wrap_scene["cues"] = [
        {"do": "arrow", "from": wrap_ids["Decorator Check"], "to": wrap_ids["Async Wrapper"]},
        {"do": "arrow", "from": wrap_ids["Decorator Check"], "to": wrap_ids["Sync Wrapper"]},
        {"do": "arrow", "from": wrap_ids["Async Wrapper"], "to": wrap_ids["Regression Test"]},
    ]
    wrap_info = review_graphic.brief(wrap_m, wrap_board, review(wrap_board, wrap_m))
    wrap_html = review_graphic.render_html(wrap_info)
    assert 'data-icon-role="wrapper"' in wrap_html
    assert 'data-icon-role="compute"' not in wrap_html
    # Async child draws curved bezier arcs and hollow coroutine ring; sync draws stepped boxes.
    assert " C " in wrap_html and 'fill-rule="evenodd"' in wrap_html
    assert "<circle " in wrap_html


def test_dark_theme_render_draw_gate_and_poster_guard(tmp_path: Path) -> None:
    from xplico.presentation import poster_guard
    from xplico.styles import SLAB_TONES_DARK, slab_tone

    assert slab_tone("mint", theme="dark") == SLAB_TONES_DARK["mint"]
    assert SLAB_TONES_DARK["mint"].top == "#122B24"
    assert SLAB_TONES_DARK["mint"].accent == "#34D399"
    assert SLAB_TONES_DARK["lavender"].top == "#1E1B3A"
    assert SLAB_TONES_DARK["sky"].top == "#0F2438"
    assert SLAB_TONES_DARK["rose"].top == "#2E1620"
    assert SLAB_TONES_DARK["amber"].top == "#2C2112"

    m, board = _chain_board(
        [
            "Parse Request",
            "Route Branches",
            "Guard Policy",
            "Regression Test",
        ]
    )
    info = review_graphic.brief(m, board, review(board, m))
    dark_html = review_graphic.render_html(info, theme="dark")
    assert 'data-theme="dark"' in dark_html
    assert "#0E1320" in dark_html
    assert "#1C2538" in dark_html
    assert "#ECEFF4" in dark_html
    assert "#94A3B8" in dark_html
    assert "background:#FFFFFF" not in dark_html

    brief_payload = {
        "mode": "review",
        "lines": [{"role": line.role, "text": line.text} for line in info.lines],
    }
    dark_png = tmp_path / "dark-poster.png"
    review_graphic.draw(info, dark_png, theme="dark")
    assert dark_png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    assert poster_guard.validate_review_poster(brief_payload, dark_html, dark_png) == []
    assert (
        poster_guard.validate_review_dom_metrics(
            {
                "theme": "dark",
                "wordCount": 12,
                "textRects": [{"x": 72, "y": 64, "w": 300, "h": 50, "callout": -1}],
                "slabs": [
                    {
                        "id": "s1",
                        "rect": {"x": 570, "y": 200, "w": 780, "h": 240},
                        "icons": 1,
                    },
                    {
                        "id": "s2",
                        "rect": {"x": 570, "y": 500, "w": 780, "h": 240},
                        "icons": 1,
                    },
                ],
                "iconsTotal": 2,
                "graphicRect": {"x": 480, "y": 200, "w": 960, "h": 560},
                "dotGrid": {
                    "hasPattern": True,
                    "used": True,
                    "width": 24,
                    "height": 24,
                    "dotR": 1.3,
                },
                "bodyBg": "rgb(14, 19, 32)",
                "htmlBg": "rgb(14, 19, 32)",
                "callouts": [],
                "leaders": [],
                "anchors": [],
            }
        )
        == []
    )
    bad_dark = poster_guard.validate_review_dom_metrics(
        {
            "theme": "dark",
            "wordCount": 12,
            "textRects": [{"x": 72, "y": 64, "w": 300, "h": 50, "callout": -1}],
            "slabs": [
                {"id": "s1", "rect": {"x": 570, "y": 200, "w": 780, "h": 240}, "icons": 1},
                {"id": "s2", "rect": {"x": 570, "y": 500, "w": 780, "h": 240}, "icons": 1},
            ],
            "iconsTotal": 2,
            "graphicRect": {"x": 480, "y": 200, "w": 960, "h": 560},
            "dotGrid": {"hasPattern": True, "used": True, "width": 24, "height": 24, "dotR": 1.3},
            "bodyBg": "rgb(255, 255, 255)",
            "htmlBg": "rgb(255, 255, 255)",
            "callouts": [],
            "leaders": [],
            "anchors": [],
        }
    )
    assert any("not dark" in msg for msg in bad_dark)

    decision = gate(dark_png, info)
    assert decision.verdict == "pass", (decision.missing, decision.invented, decision.detail)
    assert all(relation["drawn"] for relation in decision.detail.get("relations", []))

    with pytest.raises(ValueError, match="theme"):
        review_graphic.render_html(info, theme="sepia")


def test_dark_mode_pipeline_renders_dark_local_poster(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from xplico.pipeline import run_explain
    from xplico.scenarios import load_fixture
    from xplico.verification import EligibilityPolicy

    shop_board = Path(__file__).resolve().parent / "data" / "boards" / "shop.json"
    source, ref = load_fixture("shop", tmp_path / "store")
    seen_themes: list[str] = []
    orig_render = review_graphic.render_html
    orig_draw = review_graphic.draw

    def wrap_render(info: InfographicBrief, *, theme: str = "light") -> str:
        seen_themes.append(f"html:{theme}")
        return orig_render(info, theme=theme)

    def wrap_draw(info: InfographicBrief, path: Path, *, theme: str = "light") -> None:
        seen_themes.append(f"draw:{theme}")
        orig_draw(info, path, theme=theme)

    monkeypatch.setattr(review_graphic, "render_html", wrap_render)
    monkeypatch.setattr(review_graphic, "draw", wrap_draw)
    res = run_explain(
        source,
        ref,
        lambda: 0.0,
        EligibilityPolicy(),
        tmp_path / "out",
        board_path=shop_board,
        voice="none",
        look_name="dark",
        local_infographic=True,
        allow_silent_preview=True,
    )
    assert seen_themes == ["html:dark", "draw:dark", "html:dark"]
    review_html = (res.out_dir / "infographic" / "review.html").read_text(encoding="utf-8")
    assert 'data-theme="dark"' in review_html
    assert res.infographic is not None and res.infographic.is_file()


def test_path_re_does_not_strip_method_names_like_z_compile() -> None:
    assert review_graphic._PATH_RE.findall("Close z.compile codegen gaps") == []
    assert review_graphic._PATH_RE.findall("foo.c src/foo.c:12 bar.py:10-20") == [
        "foo.c",
        "src/foo.c:12",
        "bar.py:10-20",
    ]
    m = _map([_file("src/compile.ts", "code", 4, 0, 10)])
    m["title"] = "Close z.compile codegen gaps"
    headline = review_graphic._headline(m, {})
    assert "Ompile" not in headline
    assert "ompile" not in headline.lower().split()
    assert headline == "Close Z Compile Codegen Gaps"


def test_headline_tie_breaker_acronyms_and_no_dangling_prepositions() -> None:
    # cli#15360: tied noise score prefers board_raw over map_raw.
    cli_map = _map([_file("src/auth.go", "code", 4, 0, 10)])
    cli_map["title"] = "Protect token refresh against hung requests"
    assert (
        review_graphic._headline(cli_map, {"title": "Protect token refresh"})
        == "Protect Token Refresh"
    )

    # curl#23007: tied noise score prefers board_raw and keeps MQTT uppercase.
    curl_map = _map([_file("lib/mqtt.c", "code", 4, 0, 10)])
    curl_map["title"] = "Fix mqtt disconnect before handshake completes"
    assert (
        review_graphic._headline(curl_map, {"title": "Fix mqtt connection reset"})
        == "Fix MQTT Connection Reset"
    )

    # ripgrep#3621 and dangling preposition cases never truncate mid-phrase.
    rg_map = _map([_file("crates/printer/src/path.rs", "code", 4, 0, 10)])
    rg_map["title"] = "Replace control characters in file names"
    assert review_graphic._headline(rg_map, {}) == "Replace Control Characters"
    assert review_graphic._headline(cli_map, {}) == "Protect Token Refresh"
    assert review_graphic._headline(curl_map, {}) == "Fix MQTT Disconnect"

    # Acronym casing preserves common protocol and tooling tokens even when lowercase/titlecased.
    expected_acronyms = {
        "mqtt": "MQTT",
        "Mqtt": "MQTT",
        "http": "HTTP",
        "https": "HTTPS",
        "tcp": "TCP",
        "udp": "UDP",
        "tls": "TLS",
        "ssl": "SSL",
        "ssh": "SSH",
        "dns": "DNS",
        "json": "JSON",
        "yaml": "YAML",
        "html": "HTML",
        "css": "CSS",
        "sql": "SQL",
        "api": "API",
        "cli": "CLI",
        "url": "URL",
        "uri": "URI",
        "pr": "PR",
        "prs": "PRs",
        "ci": "CI",
        "cd": "CD",
        "cpu": "CPU",
        "gpu": "GPU",
        "io": "IO",
        "os": "OS",
        "utf": "UTF",
        "ascii": "ASCII",
        "iife": "IIFE",
        "ast": "AST",
        "dom": "DOM",
        "svg": "SVG",
        "png": "PNG",
        "pdf": "PDF",
        "ocr": "OCR",
        "tts": "TTS",
        "eof": "EOF",
        "rpc": "RPC",
        "jwt": "JWT",
    }
    for raw, want in expected_acronyms.items():
        assert review_graphic._titlecase_token(raw, is_edge=False) == want


def test_multi_scene_slabs_excludes_entry_group_from_duplicate_selection() -> None:
    m = _map([_file("crates/printer/src/path.rs", "code", 10, 2, 12)])
    m["title"] = "Replace control characters in file names"
    board = {
        "scenes": [
            {
                "type": "groups",
                "groups": [
                    {"id": "a0", "tone": "change", "title": "Raw file path", "sub": "input"},
                    {"id": "a1", "tone": "info", "title": "Escaped output", "sub": "escaped"},
                    {"id": "a2", "tone": "part", "title": "Terminal sink", "sub": "stdout"},
                ],
                "cues": [{"do": "arrow", "from": "a0", "to": "a1"}],
            },
            {
                "type": "groups",
                "groups": [
                    {"id": "b0", "tone": "part", "title": "Scan bytes", "sub": "scan"},
                    {"id": "b1", "tone": "change", "title": "Control filter", "sub": "replace"},
                    {"id": "b2", "tone": "part", "title": "Buffer write", "sub": "write"},
                ],
                "cues": [{"do": "arrow", "from": "b0", "to": "b1"}],
            },
            {
                "type": "groups",
                "groups": [
                    {"id": "c0", "tone": "good", "title": "Regression tests", "sub": "tests"},
                    {"id": "c1", "tone": "part", "title": "Windows paths", "sub": "win"},
                    {"id": "c2", "tone": "part", "title": "Unix paths", "sub": "unix"},
                ],
                "cues": [{"do": "arrow", "from": "c0", "to": "c1"}],
            },
        ]
    }
    slabs = review_graphic.plan_slabs(m, board)
    labels = [slab.label for slab in slabs]
    assert "Raw File Path" in labels
    assert "Raw File Path Layer" not in labels
    assert "Escaped Output" in labels
    assert len(labels) == 4
