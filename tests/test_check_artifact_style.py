"""Cross-PR artifact style verifier: missing prints, undefined headings, collisions, fonts, overflow."""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import zlib
from pathlib import Path
from types import ModuleType
from typing import Any, cast

import pytest

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "scripts" / "check_artifact_style.py"


def _load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("check_artifact_style", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _png_1x1() -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(kind + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", crc)

    header = struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(b"\x00\x00\x00\x00\x00"))
        + chunk(b"IEND", b"")
    )


def _inputs(*, arrow: bool, list_heading: bool) -> tuple[dict[str, Any], dict[str, Any]]:
    path = "src/oracle.py"
    lines = ["if status == 404:", '    return "not_found"', "    return undefined"]
    captured: dict[str, Any] = {
        "pr": "o/r#7",
        "title": "Handle a missing reference",
        "author": "ann",
        "base_sha": "1" * 40,
        "head_sha": "2" * 40,
        "files": [
            {
                "path": path,
                "kind": "code",
                "status": "modified",
                "added": 3,
                "removed": 0,
                "hunks": [
                    {
                        "old_start": 1,
                        "new_start": 1,
                        "lines": [
                            {"op": "+", "new": i + 1, "old": None, "text": text}
                            for i, text in enumerate(lines)
                        ],
                    }
                ],
            }
        ],
        "symbols": [],
        "edges": [],
        "tour": [],
        "brief": {
            "files": [{"path": path, "kind": "code", "added": 3, "removed": 0}],
            "checks": [],
            "look_first": [],
            "mismatches": [],
        },
    }
    cite = [
        {"line": f"{path}:1", "match": "404"},
        {"line": f"{path}:2", "match": "not_found"},
        {"line": f"{path}:3", "match": "undefined"},
    ]
    scenes: list[dict[str, Any]] = [
        {
            "type": "title",
            "kicker": "o/r #7",
            "title": "Handle a missing reference",
            "meta": "ann · +3 −0",
            "say": ["A small change lands."],
            "cues": [],
        }
    ]
    if list_heading:
        scenes.append(
            {
                "type": "list",
                "heading": "Checks for the change",
                "tone": "good",
                "mark": "✓",
                "items": [
                    {"id": "one", "text": "404", "tone": "proof", "cite": f"{path}:1"},
                    {"id": "two", "text": "not_found", "tone": "good", "cite": f"{path}:2"},
                ],
                "say": ["Tests cover both results."],
                "cues": [{"at": [0, 0.1], "do": "items", "step": 0.3}],
            }
        )
    else:
        groups = [
            {
                "id": "g0",
                "col": 0,
                "title": "Left group",
                "sub": "Alpha bravo charlie delta echo",
                "items": [{"id": "host", "text": "404"}],
            },
            {
                "id": "g1",
                "col": 1,
                "title": "Middle group",
                "sub": "Foxtrot golf hotel india juliet",
                "items": [{"id": "isolate", "text": "not_found"}],
            },
            {
                "id": "g2",
                "col": 2,
                "title": "Right group",
                "sub": "Kilo lima mike november oscar",
                "items": [{"id": "restore", "text": "undefined"}],
            },
        ]
        cues: list[dict[str, Any]] = []
        if arrow:
            cues = [
                {
                    "at": [0, 0.35],
                    "do": "arrow",
                    "from": "g0",
                    "to": "g1",
                    "label": "First link",
                    "tone": "change",
                },
                {
                    "at": [0, 0.65],
                    "do": "arrow",
                    "from": "g1",
                    "to": "g2",
                    "label": "Second long path",
                    "tone": "proof",
                },
            ]
        scenes.append(
            {
                "type": "groups",
                "groups": groups,
                "cite": cite,
                "say": ["A missing code now returns a named result."],
                "cues": cues,
            }
        )
    return captured, {"scenes": scenes}


def _write_render(
    root: Path,
    *,
    slug: str = "clean-pr",
    arrow: bool = False,
    list_heading: bool = False,
) -> Path:
    from xplico.explainer import render as explainer_render
    from xplico.explainer.check import verify_board
    from xplico.explainer.page import render_page
    from xplico.explainer.voice import NoneBackend

    captured, board = _inputs(arrow=arrow, list_heading=list_heading)
    facts = verify_board(board, captured)
    out = root / slug / "owner-repo-7-222222222222"
    out.mkdir(parents=True)
    explainer_render.render(
        board,
        captured,
        facts,
        out,
        NoneBackend(),
        None,
        keys_only=True,
        look_name="stripe-editorial",
    )
    render_page(
        board,
        captured,
        out,
        float(board["scenes"][-1]["end"]),
        has_video=False,
        look_name="stripe-editorial",
    )
    (out / "run.json").write_text(
        json.dumps(
            {
                "pr": captured["pr"],
                "check_passed": True,
                "infographic": {"status": "passed", "verdict": "pass"},
            }
        ),
        encoding="utf-8",
    )
    (out / "infographic.png").write_bytes(_png_1x1())
    (out / "review.json").write_text(json.dumps({"status": "pending"}), encoding="utf-8")
    return out


def _run_cli(*args: str, as_json: bool = False) -> subprocess.CompletedProcess[str]:
    command = [sys.executable, str(SCRIPT)]
    if as_json:
        command.append("--json")
    command.extend(args)
    return subprocess.run(
        command,
        capture_output=True,
        text=True,
        check=False,
        env=dict(os.environ),
    )


def _report(result: subprocess.CompletedProcess[str]) -> dict[str, Any]:
    assert result.returncode in (0, 1), result.stderr
    return cast(dict[str, Any], json.loads(result.stdout))


def _findings(result: subprocess.CompletedProcess[str]) -> list[dict[str, Any]]:
    report = _report(result)
    assert len(report["renders"]) == 1, report
    return cast(list[dict[str, Any]], report["renders"][0]["findings"])


def test_no_render_directories_exits_nonzero(tmp_path: Path) -> None:
    result = _run_cli(str(tmp_path), as_json=True)
    report = _report(result)
    assert result.returncode == 1
    assert report["status"] == "FAIL"
    assert report["renders"] == []
    assert "no render directories" in result.stdout


def test_truncated_png_and_invalid_utf8_artifacts_are_reported(tmp_path: Path) -> None:
    module = _load_script()
    render = tmp_path / "render"
    render.mkdir()
    (render / "run.json").write_bytes(b"\xff\xfe")
    (render / "review.json").write_bytes(b"\xff\xfe")
    png = _png_1x1()
    (render / "infographic.png").write_bytes(png[:-12])

    findings = module.check_artifacts(render)
    messages = [(item.category, item.message) for item in findings]
    assert any(
        category == "artifacts" and "not a readable PNG" in message
        for category, message in messages
    ), messages
    assert (
        sum(category == "artifacts" and "cannot read" in message for category, message in messages)
        == 2
    ), messages

    (render / "run.json").write_text("{}", encoding="utf-8")
    (render / "review.json").write_text("{}", encoding="utf-8")
    (render / "infographic.png").write_bytes(png)
    assert module.check_artifacts(render) == []


def test_published_artifacts_are_not_masked_by_candidates(tmp_path: Path) -> None:
    module = _load_script()
    render = tmp_path / "render"
    (render / "infographic").mkdir(parents=True)
    (render / "infographic" / "local.png").write_bytes(_png_1x1())
    (render / "infographic" / "candidate-01.png").write_bytes(_png_1x1())
    (render / "review-request.json").write_text("{}", encoding="utf-8")
    (render / "run.json").write_text(json.dumps({"pr": "o/r#7"}), encoding="utf-8")

    missing = module.check_artifacts(render)
    by_category = [(item.category, item.message) for item in missing]
    assert any(
        category == "artifacts" and "infographic.png" in message and "candidate" in message
        for category, message in by_category
    ), by_category
    assert any(
        category == "artifacts" and "review.json" in message and "review-request.json" in message
        for category, message in by_category
    ), by_category

    (render / "infographic.png").write_bytes(_png_1x1())
    (render / "review.json").write_text(json.dumps({"status": "pending"}), encoding="utf-8")
    assert module.check_artifacts(render) == []


@pytest.mark.parametrize("rooted", [True, False])
def test_clean_render_passes_and_ignores_code_token_undefined(tmp_path: Path, rooted: bool) -> None:
    pytest.importorskip("playwright.sync_api")
    renders = tmp_path / "renders"
    render = _write_render(renders, slug="clean-pr")
    result = _run_cli(str(renders if rooted else render), as_json=True)
    report = _report(result)
    assert result.returncode == 0, report
    assert report["status"] == "PASS"
    entry = report["renders"][0]
    assert entry["pr"] == "o/r#7"
    assert entry["findings"] == []


def test_undefined_list_heading_names_pr_and_scene(tmp_path: Path) -> None:
    pytest.importorskip("playwright.sync_api")
    renders = tmp_path / "renders"
    render = _write_render(renders, slug="svelte-19013", list_heading=True)
    page = render / "page.html"
    html = page.read_text(encoding="utf-8")
    needle = '"heading": "Checks for the change"'
    assert needle in html
    page.write_text(html.replace(needle, '"heading": "undefined"'), encoding="utf-8")

    result = _run_cli(str(renders))
    assert result.returncode == 1
    assert "FAIL svelte-19013 (o/r#7)" in result.stdout
    assert "[undefined] scene 2 (list):" in result.stdout
    assert 'literal "undefined"' in result.stdout
    assert "visible heading" in result.stdout
    assert "1 failed" in result.stdout


def test_settled_arrow_label_collision_fails_scene(tmp_path: Path) -> None:
    pytest.importorskip("playwright.sync_api")
    render = _write_render(tmp_path / "renders", slug="groups-collision", arrow=True)
    page = render / "page.html"
    html = page.read_text(encoding="utf-8")
    assert "</head>" in html
    page.write_text(
        html.replace(
            "</head>",
            "<style>:root{--xplico-system-view:0}"
            '#scale .galabel:not([style*="hidden"]){left:600px !important;top:423px !important;'
            "width:900px !important;transform:none !important}</style></head>",
            1,
        ),
        encoding="utf-8",
    )
    result = _run_cli(str(render), as_json=True)
    report = _report(result)
    assert result.returncode == 1
    findings = _findings(result)
    collisions = [item for item in findings if item["category"] == "collision"]
    assert collisions, findings
    assert all(item["scene"] == "scene 2 (groups)" for item in collisions), collisions
    text = "\n".join(str(item["message"]) for item in collisions)
    assert "Second long path" in text and "Foxtrot golf hotel india juliet" in text, text
    assert "Second long path" in text and "Kilo lima mike november oscar" in text, text
    assert report["renders"][0]["status"] == "FAIL"


def test_font_fallback_when_bundled_face_is_missing(tmp_path: Path) -> None:
    pytest.importorskip("playwright.sync_api")
    renders = tmp_path / "renders"
    render = _write_render(renders, slug="font-fallback")
    page = render / "page.html"
    html = page.read_text(encoding="utf-8")
    mutated, count = re.subn(
        r"@font-face\s*\{[^}]*\"Plus Jakarta Sans\"[^}]*\}",
        "",
        html,
        count=1,
        flags=re.DOTALL,
    )
    assert count == 1
    page.write_text(mutated, encoding="utf-8")

    result = _run_cli(str(renders), as_json=True)
    findings = _findings(result)
    assert result.returncode == 1
    fonts = [item for item in findings if item["category"] == "font"]
    assert fonts, findings
    text = "\n".join(str(item["message"]) for item in fonts)
    assert "desktop" in text and "mobile" in text, text
    assert "Plus Jakarta Sans" in text and "fallback" in text, text


def test_horizontal_overflow_reported_for_desktop_and_mobile(tmp_path: Path) -> None:
    pytest.importorskip("playwright.sync_api")
    renders = tmp_path / "renders"
    render = _write_render(renders, slug="overflow-pr")
    page = render / "page.html"
    html = page.read_text(encoding="utf-8")
    probe = "<div style='width:2200px;height:8px'>wide probe</div>"
    assert "</body>" in html
    page.write_text(html.replace("</body>", probe + "</body>", 1), encoding="utf-8")

    result = _run_cli(str(renders), as_json=True)
    findings = _findings(result)
    assert result.returncode == 1
    overflows = [item for item in findings if item["category"] == "overflow"]
    assert len(overflows) == 2, findings
    text = "\n".join(str(item["message"]) for item in overflows)
    assert "desktop" in text and "mobile" in text, text
    assert "horizontally" in text, text


def _review_inputs() -> tuple[dict[str, Any], dict[str, Any]]:
    path = "src/widget.py"
    lines = ["def parse_request(raw):", "    return route(raw)"]
    captured: dict[str, Any] = {
        "pr": "o/r#9",
        "title": "Route widget requests",
        "author": "ann",
        "base_sha": "1" * 40,
        "head_sha": "2" * 40,
        "files": [
            {
                "path": path,
                "kind": "code",
                "status": "modified",
                "added": 2,
                "removed": 0,
                "hunks": [
                    {
                        "old_start": 1,
                        "new_start": 1,
                        "lines": [
                            {"op": "+", "new": index + 1, "old": None, "text": text}
                            for index, text in enumerate(lines)
                        ],
                    }
                ],
            }
        ],
        "symbols": [],
        "edges": [],
        "tour": [],
        "brief": {
            "files": [{"path": path, "kind": "code", "added": 2, "removed": 0}],
            "checks": [],
            "look_first": [],
            "mismatches": [],
        },
    }
    board: dict[str, Any] = {
        "scenes": [
            {
                "type": "groups",
                "groups": [
                    {"id": "g0", "title": "Parse request", "sub": "Reads tokens", "items": []},
                    {"id": "g1", "title": "Route branches", "sub": "Splits paths", "items": []},
                    {"id": "g2", "title": "Guard check", "sub": "Validates policy", "items": []},
                ],
                "cues": [
                    {"do": "arrow", "from": "g0", "to": "g1"},
                    {"do": "arrow", "from": "g1", "to": "g2"},
                ],
            }
        ]
    }
    return captured, board


def _review_info() -> Any:
    from xplico.explainer.review import review
    from xplico.presentation import review_graphic

    captured, board = _review_inputs()
    return review_graphic.brief(captured, board, review(board, captured))


def _write_review_render(root: Path, *, slug: str = "review-pr") -> Path:
    from xplico.presentation import infographic, review_graphic

    render = _write_render(root, slug=slug)
    info = _review_info()
    review_graphic.draw(info, render / "infographic.png")
    infographic.write_brief_json(info, render / "infographic" / "brief.json")
    (render / "infographic" / "review.html").write_text(
        review_graphic.render_html(info), encoding="utf-8"
    )
    return render


def _raw_png(path: Path, width: int, height: int, rows: list[bytes]) -> Path:
    def chunk(kind: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(kind + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", crc)

    raw = b"".join(b"\x00" + row for row in rows)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw, 1))
        + chunk(b"IEND", b"")
    )
    return path


def _synthetic_raster_png(path: Path, *, width: int = 200, height: int = 120) -> Path:
    white = bytes((255, 255, 255))
    sky = bytes((184, 221, 251))
    rows = []
    for y in range(height):
        rows.append((sky if y < height // 5 else white) * width)
    return _raw_png(path, width, height, rows)


def _solid_png(
    path: Path, color: tuple[int, int, int], *, width: int = 200, height: int = 120
) -> Path:
    pixel = bytes(color)
    return _raw_png(path, width, height, [pixel * width for _ in range(height)])


def test_review_style_constants_match_contract() -> None:
    module = _load_script()
    assert module.MAX_REVIEW_WORDS == 36
    assert module.MIN_CALLOUT_WORDS == 2
    assert module.MAX_CALLOUT_WORDS == 6
    assert module.MAX_TEXT_AREA_RATIO == 0.10
    assert module.MIN_GRAPHIC_AREA_RATIO == 0.20
    assert module.MIN_GRAPHIC_TO_TEXT_AREA == 4.0
    assert module.MIN_GRAPHIC_WIDTH_RATIO == 0.45
    assert module.MIN_GRAPHIC_HEIGHT_RATIO == 0.50
    for selector in (
        ".stats",
        ".ratio",
        ".review",
        ".evidence",
        ".evidence-list",
        ".chip",
        "footer",
        ".coverage-bar",
        ".layer-copy",
        ".compare-card",
        ".compare-strip",
    ):
        assert selector in module.BANNED_REVIEW_SELECTORS


def test_clean_review_render_passes_dom_brief_and_raster(tmp_path: Path) -> None:
    pytest.importorskip("playwright.sync_api")
    renders = tmp_path / "renders"
    render = _write_review_render(renders)
    result = _run_cli(str(render), as_json=True)
    report = _report(result)
    assert result.returncode == 0, report
    assert report["status"] == "PASS"
    assert report["renders"][0]["findings"] == []
    module = _load_script()
    assert module._raster_style_findings(render / "infographic.png") == []


def test_missing_review_html_fails_review_render(tmp_path: Path) -> None:
    pytest.importorskip("playwright.sync_api")
    renders = tmp_path / "renders"
    render = _write_review_render(renders)
    (render / "infographic" / "review.html").unlink()
    result = _run_cli(str(renders), as_json=True)
    findings = _findings(result)
    assert result.returncode == 1
    style = [item for item in findings if item["category"] == "style"]
    assert any("review.html" in item["message"] for item in style), style
    assert "missing infographic/review.html" in "\n".join(item["message"] for item in style)


def test_review_brief_rejects_legacy_prose_roles(tmp_path: Path) -> None:
    pytest.importorskip("playwright.sync_api")
    render = _write_review_render(tmp_path / "renders")
    brief_path = render / "infographic" / "brief.json"
    payload = json.loads(brief_path.read_text())
    payload["lines"] = [
        {"role": "headline", "text": "Route Widget Requests"},
        {"role": "subtitle", "text": "2 changed files"},
        {"role": "node", "text": "Parse Request"},
        {"role": "node", "text": "Route Branches"},
        {"role": "label", "text": "Where to review"},
        {"role": "panel", "text": "Does route work?"},
        {"role": "row", "text": "widget.py:10"},
        {"role": "chip", "text": "No changed source lines cited"},
        {"role": "footer", "text": "Partial coverage"},
    ]
    brief_path.write_text(json.dumps(payload), encoding="utf-8")
    result = _run_cli(str(render), as_json=True)
    findings = _findings(result)
    assert result.returncode == 1
    style_text = "\n".join(str(item["message"]) for item in findings if item["category"] == "style")
    for role in ("subtitle", "label", "panel", "row", "chip", "footer"):
        assert f"forbidden {role!r} line" in style_text, style_text
    assert "changed-file stats" in style_text
    assert "path:line badge" in style_text


def test_old_dashboard_html_drift_is_rejected(tmp_path: Path) -> None:
    pytest.importorskip("playwright.sync_api")
    render = _write_review_render(tmp_path / "renders")
    old_html = """<!doctype html><html><head><meta charset="utf-8"><style>
    body{margin:0;background:#f6f9fc;font:26px sans-serif;color:#0a2540}
    .stats{height:44px}.ratio{height:8px}.review{display:block}
    .evidence{border-radius:16px;background:#fff}.chip{border-radius:16px;background:#fff}
    .layer-copy{padding:20px}.compare-card{border-radius:18px;background:#eefaf3}
    .compare-strip{border-radius:18px;background:#fdf1f2}
    footer{position:absolute;left:0;bottom:0;width:1920px;height:110px;background:#f6f9fc}
    </style></head><body><div class="stats">2 changed files · 7 lines added</div>
    <div class="ratio"><i></i></div>
    <section class="review"><h2>Where to review</h2>
    <article class="evidence"><b>Does a change work?</b><code>src/widget.py:10</code></article>
    <p class="chip">No changed source lines cited</p><p>Partial coverage · Scenes cite 1 of 2 changed files</p>
    <div class="compare-card">Compare card</div><div class="compare-strip">Strip</div>
    <div class="layer-copy">Layer</div><footer>Coverage footer</footer></section></body></html>"""
    (render / "infographic" / "review.html").write_text(old_html, encoding="utf-8")
    result = _run_cli(str(render), as_json=True)
    findings = _findings(result)
    assert result.returncode == 1
    style = [item for item in findings if item["category"] == "style"]
    text = "\n".join(str(item["message"]) for item in style)
    for selector in (".stats", ".ratio", ".review", ".evidence", ".chip", "footer"):
        assert selector in text, (selector, text)
    assert "changed-file stats" in text and "line stats" in text
    assert "Where to review" in text and "path:line badge" in text
    assert "text card" in text and "footer bar" in text
    assert "missing [data-graphic]" in text
    assert "needs 2 to 6 [data-slab]" in text


def test_review_html_drift_mutations_fail_loudly(tmp_path: Path) -> None:
    playwright = pytest.importorskip("playwright.sync_api")
    from xplico.presentation import review_graphic

    module = _load_script()
    info = _review_info()
    clean = review_graphic.render_html(info)

    def findings_for(name: str, markup: str) -> list[str]:
        path = tmp_path / f"{name}.html"
        path.write_text(markup, encoding="utf-8")
        with playwright.sync_playwright() as driver:
            browser = driver.chromium.launch(headless=True)
            try:
                return [finding.message for finding in module.inspect_review_html(browser, path)]
            finally:
                browser.close()

    assert findings_for("clean", clean) == []

    card = (
        '<div style="position:absolute;left:200px;top:300px;width:600px;height:300px;'
        'border-radius:18px;background:#eef4ff">Legacy summary card</div></body>'
    )
    card_messages = findings_for("card", clean.replace("</body>", card, 1))
    assert any("text card" in message for message in card_messages), card_messages

    footer = (
        '<div style="position:absolute;left:0;bottom:0;width:1920px;height:110px;'
        'background:#f6f9fc">Coverage footer</div></body>'
    )
    footer_messages = findings_for("footer", clean.replace("</body>", footer, 1))
    assert any("footer bar" in message for message in footer_messages), footer_messages

    stats = '<div class="stats">2 changed files</div></body>'
    stats_messages = findings_for("stats", clean.replace("</body>", stats, 1))
    assert any(".stats" in message for message in stats_messages), stats_messages
    assert any("changed-file stats" in message for message in stats_messages), stats_messages

    missing_leader = clean.replace(
        'data-leader="parse-request" data-for="parse-request"',
        'data-gone="parse-request"',
        1,
    )
    leader_messages = findings_for("leader", missing_leader)
    assert any("no matching [data-leader]" in message for message in leader_messages), (
        leader_messages
    )

    missing_icon = clean.replace("<g data-icon ", '<g class="plain-icon" ', 1)
    icon_messages = findings_for("icon", missing_icon)
    assert any("one [data-icon] per slab" in message for message in icon_messages), icon_messages

    colliding = clean.replace(
        'data-for="parse-request" style="top:',
        'data-for="parse-request" style="left:600px;top:420px;--old:',
        1,
    )
    collision_messages = findings_for("collision", colliding)
    assert any("overlaps slab" in message for message in collision_messages), collision_messages

    long_words = " ".join(f"Word{index}" for index in range(30))
    too_wordy = clean.replace("</h1>", f" {long_words}</h1>", 1)
    word_messages = findings_for("words", too_wordy)
    assert any("visible words" in message for message in word_messages), word_messages

    one_word_callout = re.sub(
        r'(<div class="callout right" data-callout data-for="parse-request"[^>]*>)Parse Request',
        r"\1Parse",
        clean,
        count=1,
    )
    assert one_word_callout != clean
    callout_messages = findings_for("callout-words", one_word_callout)
    assert any("callout 'Parse' has 1 words" in message for message in callout_messages), (
        callout_messages
    )


def test_split_slab_missing_child_and_failed_leaders_fail_loudly(tmp_path: Path) -> None:
    playwright = pytest.importorskip("playwright.sync_api")
    from xplico.explainer.review import review
    from xplico.presentation import review_graphic

    module = _load_script()
    captured, board = _review_inputs()
    scene = board["scenes"][0]
    scene["groups"] = [
        {"id": "g0", "title": "Parse request", "sub": "Reads tokens", "items": []},
        {"id": "g1", "title": "Async wrapper", "sub": "Awaits view", "items": []},
        {"id": "g2", "title": "Sync wrapper", "sub": "Keeps sync path", "items": []},
        {"id": "g3", "title": "Guard check", "sub": "Validates policy", "items": []},
    ]
    scene["cues"] = [
        {"do": "arrow", "from": "g0", "to": "g1"},
        {"do": "arrow", "from": "g0", "to": "g2"},
        {"do": "arrow", "from": "g1", "to": "g3"},
    ]
    info = review_graphic.brief(captured, board, review(board, captured))
    clean = review_graphic.render_html(info)
    assert clean.count("data-split-child") == 2
    broken = clean.replace("data-split-child", 'data-xchild="1"', 1)
    detached_leader = re.sub(
        r'(<path data-leader="[^"]+" data-for="[^"]+" d=")[^"]+"',
        r'\1M 10 10 L 40 40"',
        clean,
        count=1,
    )
    assert detached_leader != clean
    missing_anchors = re.sub(r'<circle data-anchor="[^"]+"[^>]*/>', "", clean)
    assert missing_anchors != clean
    path = tmp_path / "split-broken.html"
    leader_path = tmp_path / "leader-broken.html"
    anchor_path = tmp_path / "anchor-broken.html"
    path.write_text(broken, encoding="utf-8")
    leader_path.write_text(detached_leader, encoding="utf-8")
    anchor_path.write_text(missing_anchors, encoding="utf-8")
    with playwright.sync_playwright() as driver:
        browser = driver.chromium.launch(headless=True)
        try:
            messages = [finding.message for finding in module.inspect_review_html(browser, path)]
            leader_messages = [
                finding.message for finding in module.inspect_review_html(browser, leader_path)
            ]
            anchor_messages = [
                finding.message for finding in module.inspect_review_html(browser, anchor_path)
            ]
        finally:
            browser.close()
    assert any(
        "split slab" in message and "1 [data-split-child]" in message for message in messages
    ), messages
    assert any("at least 2 [data-split-child]" in message for message in messages), messages
    assert any("does not attach within" in message for message in leader_messages), leader_messages
    assert any("does not end on a circular anchor dot" in message for message in anchor_messages), (
        anchor_messages
    )


def test_png_only_raster_fallback_checks_canvas_and_ocr(tmp_path: Path) -> None:
    module = _load_script()
    light = _synthetic_raster_png(tmp_path / "light.png")
    assert module._raster_style_findings(light) == []

    dark = _solid_png(tmp_path / "dark.png", (8, 12, 24))
    dark_messages = [finding.message for finding in module._raster_style_findings(dark)]
    assert any("not light" in message for message in dark_messages), dark_messages
    assert any("dark coverage" in message for message in dark_messages), dark_messages
    assert any("colored area" in message for message in dark_messages), dark_messages

    flat = _solid_png(tmp_path / "flat.png", (255, 255, 255))
    flat_messages = [finding.message for finding in module._raster_style_findings(flat)]
    assert any("colored area" in message for message in flat_messages), flat_messages

    if shutil.which("tesseract"):
        playwright = pytest.importorskip("playwright.sync_api")
        words = " ".join(f"Alpha{index}" for index in range(48))
        html = (
            '<!doctype html><html><body style="margin:0;background:#fff;color:#0a2540;'
            "font:28px sans-serif\"><div style='padding:40px'>"
            + " ".join([words[: len(words) // 2], words[len(words) // 2 :]])
            + "</div></body></html>"
        )
        page_path = tmp_path / "wordy.html"
        page_path.write_text(html, encoding="utf-8")
        wordy = tmp_path / "wordy.png"
        with playwright.sync_playwright() as driver:
            browser = driver.chromium.launch(headless=True)
            try:
                page = browser.new_page(viewport={"width": 1200, "height": 800})
                page.goto(page_path.as_uri())
                page.screenshot(path=str(wordy))
            finally:
                browser.close()
        word_messages = [finding.message for finding in module._raster_style_findings(wordy)]
        assert any("OCR reads" in message and "> 36" in message for message in word_messages), (
            word_messages
        )


def test_png_only_render_passes_raster_fallback_and_dark_png_on_review_render_fails(
    tmp_path: Path,
) -> None:
    pytest.importorskip("playwright.sync_api")
    renders = tmp_path / "renders"
    render = _write_review_render(renders, slug="png-only")
    (render / "infographic" / "brief.json").unlink()
    (render / "infographic" / "review.html").unlink()
    result = _run_cli(str(render), as_json=True)
    report = _report(result)
    assert result.returncode == 0, report
    assert report["status"] == "PASS"

    review_render = _write_review_render(renders, slug="dark-png")
    _solid_png(review_render / "infographic.png", (8, 12, 24))
    result = _run_cli(str(review_render), as_json=True)
    findings = _findings(result)
    assert result.returncode == 1
    messages = "\n".join(str(item["message"]) for item in findings if item["category"] == "style")
    assert "not light" in messages and "dark coverage" in messages, messages
